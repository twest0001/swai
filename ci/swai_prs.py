#!/usr/bin/env python3
"""Preview every open pull request (or merge request) against its base branch and
against every other open one, post one conflict-matrix comment and suggest a
merge order that minimises conflicts. Python 3.10+ and Git 2.38+. Standard library only.

It reads Git objects only. It never checks out or runs code from a pull request,
and it runs no merge drivers or hooks. Output per pair matches the `paths` and
`ranges` fields of `swai overlap --precise --json`: line ranges are the
conflict-marker spans in Git's preview of the merged file.

Exit status: 0 done, 1 error, 2 conflicts found and --check was given."""
import argparse
import base64
import concurrent.futures
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

MARKER = "<!-- swai-pr-matrix -->"
COMMENT_LIMIT = 60000
MAX_GRID = 16
MAX_FILES_SHOWN = 12


class Failure(Exception):
    pass


# ---------------------------------------------------------------- Git plumbing

def clean_env(extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="swai", GIT_AUTHOR_EMAIL="swai@localhost",
               GIT_COMMITTER_NAME="swai", GIT_COMMITTER_EMAIL="swai@localhost")
    env.update(extra or {})
    return env


def git(repo, *args, env=None, ok=(0,)):
    cmd = ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
           "-c", "commit.gpgSign=false", *args]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env or clean_env(), timeout=1800)
    if result.returncode not in ok:
        message = result.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no message"]
        raise Failure(f"git {args[0]} failed ({result.returncode}): {message[0]}")
    result.rc = result.returncode
    return result


def text(path):
    return os.fsdecode(path)


def parse_merge_tree(out):
    """Parse `git merge-tree --write-tree -z`: tree, conflicted entries, messages."""
    parts = out.split(b"\0")
    tree = parts[0].decode()
    i, paths = 1, set()
    while i < len(parts) and parts[i]:
        paths.add(parts[i].partition(b"\t")[2])
        i += 1
    i += 1
    kinds = {}
    try:
        while i < len(parts):
            if not parts[i]:
                i += 1
                continue
            count = int(parts[i])
            names = parts[i + 1:i + 1 + count]
            kind = parts[i + 1 + count].decode(errors="replace")
            i += count + 3
            match = re.match(r"CONFLICT \((.*?)\)", kind)
            if match:
                for name in names:
                    kinds[name] = match.group(1)
    except (ValueError, IndexError):
        pass
    return tree, paths, kinds


def conflict_ranges(repo, tree, path):
    """Conflict-marker line spans of one path in a preview tree."""
    oid = f"{tree}:".encode() + path
    try:
        if int(git(repo, "cat-file", "-s", oid.decode("utf-8", "surrogateescape")).stdout) > 8_000_000:
            return []
        blob = git(repo, "cat-file", "blob", oid.decode("utf-8", "surrogateescape")).stdout
    except (Failure, ValueError):
        return []
    if b"\0" in blob:
        return []
    ranges, start = [], None
    for number, line in enumerate(blob.splitlines(), 1):
        if re.match(rb"^<{7,}( |$)", line):
            start = number
        elif start and re.match(rb"^>{7,}( |$)", line):
            ranges.append([start, number])
            start = None
    return ranges


class Scratch:
    """A bare scratch repository holding fetched refs and preview objects."""

    def __init__(self, folder, source_repo=None):
        self.path = folder
        git(folder, "init", "-q", "--bare", "--template=")
        if source_repo:
            try:
                top = text(git(source_repo, "rev-parse", "--path-format=absolute", "--git-path", "objects").stdout).strip()
                shallow = git(source_repo, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true"
            except Failure:
                top, shallow = None, True
            if top and not shallow:
                # Reuse objects of a full checkout instead of downloading them again.
                (folder / "objects/info/alternates").write_bytes(os.fsencode(top) + b"\n")

    def merge(self, left, right):
        """Merge two commits in memory. Returns (tree, {path: info}) or raises Failure."""
        result = git(self.path, "merge-tree", "--write-tree", "-z", left, right, ok=(0, 1))
        tree, paths, kinds = parse_merge_tree(result.stdout)
        if result.rc == 0:
            return tree, {}
        if not paths:
            raise Failure("unresolved merge without file entries")
        found = {}
        for path in sorted(paths):
            found[text(path)] = dict(ranges=conflict_ranges(self.path, tree, path),
                                     kind=kinds.get(path, "contents"))
        return tree, found

    def commit(self, tree, *parents):
        args = ["commit-tree", tree, "-m", "swai preview"]
        for parent in parents:
            args += ["-p", parent]
        return text(git(self.path, *args).stdout).strip()

    def is_ancestor(self, older, newer):
        return git(self.path, "merge-base", "--is-ancestor", older, newer, ok=(0, 1)).rc == 0

    def fetch(self, remote, refspecs, auth_header=None):
        env = clean_env()
        if auth_header and remote.startswith("https://"):
            env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.extraheader",
                       GIT_CONFIG_VALUE_0=auth_header)
        git(self.path, "fetch", "--no-tags", "--quiet", "--no-write-fetch-head", remote, *refspecs, env=env)

    def rev(self, ref):
        found = git(self.path, "rev-parse", "--verify", "--quiet", ref + "^{commit}", ok=(0, 1))
        return text(found.stdout).strip() if found.rc == 0 else ""


# ------------------------------------------------------------------ providers

def http_json(method, url, headers, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/json", "Content-Type": "application/json",
        "User-Agent": "swai-pr-matrix", **headers})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read()
            return (json.loads(payload) if payload else None), response.headers
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:200].replace("\n", " ")
        raise Failure(f"{method} {url.split('?')[0]} returned HTTP {e.code}: {detail}") from None
    except urllib.error.URLError as e:
        raise Failure(f"{method} {url.split('?')[0]} failed: {e.reason}") from None


def basic_auth(user, secret):
    return "Basic " + base64.b64encode(f"{user}:{secret}".encode()).decode()


class GitHub:
    name, prefix, noun = "github", "#", "pull request"

    def __init__(self, repo, token, api, server):
        self.repo, self.token = repo, token
        self.api, self.server = api.rstrip("/"), server.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28",
                        "Accept": "application/vnd.github+json"} if token else {}

    def call(self, method, path, body=None):
        return http_json(method, self.api + path, self.headers, body)

    def paged(self, path):
        items, page = [], 1
        while True:
            joiner = "&" if "?" in path else "?"
            batch, _ = self.call("GET", f"{path}{joiner}per_page=100&page={page}")
            items += batch
            if len(batch) < 100:
                return items
            page += 1

    def default_branch(self):
        return self.call("GET", f"/repos/{self.repo}")[0]["default_branch"]

    def list_open(self):
        for pr in self.paged(f"/repos/{self.repo}/pulls?state=open"):
            yield dict(number=pr["number"], title=pr.get("title") or "", author=(pr.get("user") or {}).get("login", ""),
                       labels=[l["name"] for l in pr.get("labels", [])], draft=bool(pr.get("draft")),
                       base=pr["base"]["ref"], sha=pr["head"]["sha"], ref=f"refs/pull/{pr['number']}/head",
                       url=pr.get("html_url", ""))

    def remote(self):
        return f"{self.server}/{self.repo}.git"

    def auth_header(self):
        if not self.token:
            return None
        return "AUTHORIZATION: " + basic_auth("x-access-token", self.token)

    def notes(self, number):
        return [dict(id=c["id"], body=c.get("body") or "", bot=(c.get("user") or {}).get("type") == "Bot")
                for c in self.paged(f"/repos/{self.repo}/issues/{number}/comments")]

    def post(self, number, body):
        self.call("POST", f"/repos/{self.repo}/issues/{number}/comments", {"body": body})

    def edit(self, number, note_id, body):
        self.call("PATCH", f"/repos/{self.repo}/issues/comments/{note_id}", {"body": body})


class GitLab:
    name, prefix, noun = "gitlab", "!", "merge request"

    def __init__(self, project, token, api, server, job=None):
        self.project, self.token, self.job = project, token, job
        self.api, self.server = api.rstrip("/"), server.rstrip("/")
        self.headers = {"PRIVATE-TOKEN": token} if token else ({"JOB-TOKEN": job} if job else {})
        self.path = f"{self.api}/projects/{project}"

    def call(self, method, path, body=None):
        return http_json(method, self.path + path, self.headers, body)

    def paged(self, path):
        items, page = [], 1
        while True:
            joiner = "&" if "?" in path else "?"
            batch, _ = self.call("GET", f"{path}{joiner}per_page=100&page={page}")
            items += batch
            if len(batch) < 100:
                return items
            page += 1

    def default_branch(self):
        return self.call("GET", "")[0]["default_branch"]

    def list_open(self):
        for mr in self.paged("/merge_requests?state=opened"):
            yield dict(number=mr["iid"], title=mr.get("title") or "", author=(mr.get("author") or {}).get("username", ""),
                       labels=list(mr.get("labels", [])), draft=bool(mr.get("draft") or mr.get("work_in_progress")),
                       base=mr["target_branch"], sha=mr["sha"], ref=f"refs/merge-requests/{mr['iid']}/head",
                       url=mr.get("web_url", ""))

    def remote(self):
        return f"{self.server}/{os.environ.get('CI_PROJECT_PATH', self.project)}.git"

    def auth_header(self):
        if self.token:
            user, secret = "oauth2", self.token
        elif self.job:
            user, secret = "gitlab-ci-token", self.job
        else:
            return None
        return "Authorization: " + basic_auth(user, secret)

    def notes(self, number):
        return [dict(id=n["id"], body=n.get("body") or "", bot="bot" in str(n.get("author", {}).get("username", "")).lower())
                for n in self.paged(f"/merge_requests/{number}/notes?sort=asc") if not n.get("system")]

    def post(self, number, body):
        self.call("POST", f"/merge_requests/{number}/notes", {"body": body})

    def edit(self, number, note_id, body):
        self.call("PUT", f"/merge_requests/{number}/notes/{note_id}", {"body": body})


class LocalFile:
    """Pull request list from a JSON file. For trying the tool without an API."""
    name, prefix, noun = "local", "#", "pull request"

    def __init__(self, path, remote):
        self.data = json.loads(open(path, encoding="utf-8").read())
        self._remote = remote

    def default_branch(self):
        return "main"

    def list_open(self):
        for pr in self.data:
            yield dict(number=pr["number"], title=pr.get("title", ""), author=pr.get("author", ""),
                       labels=pr.get("labels", []), draft=pr.get("draft", False), base=pr.get("base", "main"),
                       sha=pr.get("sha", ""), ref=pr.get("ref", f"refs/pull/{pr['number']}/head"), url="")

    def remote(self):
        return self._remote

    def auth_header(self):
        return None


# ------------------------------------------------------------------- analysis

def matches(values, patterns):
    return any(fnmatch.fnmatchcase(v.lower(), p.lower()) for v in values for p in patterns)


def select(prs, args):
    """Keep open PRs on the base branch. Mark the focus set by label or author."""
    chosen = [p for p in prs if p["base"] == args.base]
    if not args.include_drafts:
        chosen = [p for p in chosen if not p["draft"]]
    chosen = [p for p in chosen if not (args.exclude_labels and matches(p["labels"], args.exclude_labels))
              and not (args.exclude_authors and matches([p["author"]], args.exclude_authors))]
    narrowed = bool(args.labels or args.authors)
    for p in chosen:
        p["focus"] = (not narrowed) or matches(p["labels"], args.labels) or matches([p["author"]], args.authors)
    chosen.sort(key=lambda p: (not p["focus"], -p["number"]))
    return chosen


def pair_conflicts(scratch, left, right, jobs):
    """Merge every needed pair of PR heads in memory."""
    def one(pair):
        a, b = pair
        try:
            return pair, scratch.merge(a["sha"], b["sha"])[1], None
        except Failure as e:
            return pair, {}, str(e)
    pairs = [(a, b) for i, a in enumerate(left) for b in left[i + 1:] if a["focus"] or b["focus"]]
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        return list(pool.map(one, pairs))


def analyse(scratch, prs, base_sha, jobs):
    for p in prs:
        p.update(base_conflicts={}, error=None, stacked_on=[])
        if not p["sha"]:
            p["error"] = "head not fetched"
            continue
        try:
            if scratch.is_ancestor(p["sha"], base_sha):
                p["error"] = "already contained in the base branch"
                continue
            p["base_conflicts"] = scratch.merge(base_sha, p["sha"])[1]
        except Failure as e:
            p["error"] = str(e)
    usable = [p for p in prs if not p["error"]]
    by_ref = {f"refs/swai/pr/{p['number']}": p for p in usable}
    for a in usable:
        # One call per PR: which other heads contain this one (a stacked PR contains its parent).
        found = git(scratch.path, "for-each-ref", "--contains", a["sha"], "--format=%(refname)", "refs/swai/pr/").stdout
        for ref in found.decode().split():
            b = by_ref.get(ref)
            if b is not None and b is not a and a["sha"] != b["sha"]:
                b["stacked_on"].append(a["number"])
    pairs = []
    for (a, b), found, error in pair_conflicts(scratch, usable, usable, jobs):
        low, high = sorted((a["number"], b["number"]))
        pairs.append(dict(a=low, b=high, conflicts=found, error=error))
    return sorted(pairs, key=lambda p: (p["a"], p["b"]))


def simulate(scratch, base_sha, order, prs_by_number):
    """Merge PRs one after another into a preview of the base. A PR that conflicts is skipped."""
    current, merged, skipped = base_sha, [], {}
    for number in order:
        pr = prs_by_number[number]
        try:
            tree, found = scratch.merge(current, pr["sha"])
        except Failure:
            skipped[number] = {}
            continue
        if found:
            skipped[number] = found
            continue
        current = scratch.commit(tree, current, pr["sha"])
        merged.append(number)
    return merged, skipped


def suggest_order(scratch, base_sha, prs, pairs):
    usable = {p["number"]: p for p in prs if not p["error"]}
    degree = {n: 0 for n in usable}
    conflict_with = {n: set() for n in usable}
    for pair in pairs:
        if pair["conflicts"] and pair["a"] in usable and pair["b"] in usable:
            for x, y in ((pair["a"], pair["b"]), (pair["b"], pair["a"])):
                degree[x] += 1
                conflict_with[x].add(y)
    # PRs that already conflict with the base branch need work whatever the order. They go last.
    ready = [n for n in usable if not usable[n]["base_conflicts"]]
    late = [n for n in usable if usable[n]["base_conflicts"]]
    ready.sort(key=lambda n: (degree[n], n))
    merged, skipped = simulate(scratch, base_sha, ready, usable)
    waiting = set(skipped) | set(late)
    deferred = sorted(waiting, key=lambda n: (len(conflict_with[n] & waiting), n))
    steps = []
    for n in merged:
        steps.append(dict(pr=n, status="clean", blocked_by=[]))
    placed = set(merged)
    for n in deferred:
        blockers = sorted(conflict_with[n] & placed)
        status = "base" if usable[n]["base_conflicts"] else "rebase"
        steps.append(dict(pr=n, status=status, blocked_by=blockers))
        placed.add(n)
    steps = respect_stacking(steps, usable)
    naive_merged, _ = simulate(scratch, base_sha, sorted(usable), usable)
    return dict(steps=steps, clean=len(merged), total=len(usable), naive_clean=len(naive_merged))


def respect_stacking(steps, usable):
    """A PR stacked on another must land after the PR it contains."""
    by_number = {s["pr"]: s for s in steps}
    ordered, seen = [], set()

    def visit(number):
        if number in seen:
            return
        seen.add(number)
        for dependency in usable[number]["stacked_on"]:
            if dependency in by_number:
                visit(dependency)
        ordered.append(by_number[number])
    for s in steps:
        visit(s["pr"])
    return ordered


def run_analysis(args, provider, prs, folder):
    scratch = Scratch(folder, args.repo)
    refspecs = [f"+refs/heads/{args.base}:refs/swai/base"]
    refspecs += [f"+{p['ref']}:refs/swai/pr/{p['number']}" for p in prs]
    remote = args.remote or provider.remote()
    header = None if args.no_auth else provider.auth_header()
    try:
        scratch.fetch(remote, refspecs, header)
    except Failure:
        # One closed or unreachable head must not hide the others.
        scratch.fetch(remote, refspecs[:1], header)
        for p in prs:
            try:
                scratch.fetch(remote, [f"+{p['ref']}:refs/swai/pr/{p['number']}"], header)
            except Failure:
                pass
    base_sha = scratch.rev("refs/swai/base")
    if not base_sha:
        raise Failure(f"could not fetch base branch {args.base!r}")
    for p in prs:
        p["sha"] = scratch.rev(f"refs/swai/pr/{p['number']}")
    pairs = analyse(scratch, prs, base_sha, args.jobs)
    order = suggest_order(scratch, base_sha, prs, pairs)
    return dict(version=1, provider=provider.name, base=dict(name=args.base, sha=base_sha),
                prs=[{k: p[k] for k in ("number", "title", "author", "labels", "draft", "focus", "sha", "url",
                                        "base_conflicts", "error", "stacked_on")} for p in prs],
                pairs=pairs, order=order, truncated=0)


# ------------------------------------------------------------------ rendering

def esc(value, limit=60):
    value = re.sub(r"[\x00-\x1f\x7f]", " ", str(value))
    if len(value) > limit:
        value = value[:limit - 1] + "…"
    value = re.sub(r"([\\`*_\[\]|~<>&])", r"\\\1", value)
    return value.replace("@", "@​")


def code(value):
    value = re.sub(r"[\x00-\x1f\x7f]", " ", str(value))
    fence = "`" * (max([len(m) for m in re.findall(r"`+", value)] + [0]) + 1)
    return f"{fence} {value} {fence}" if value.startswith("`") or value.endswith("`") else f"{fence}{value}{fence}"


def span(ranges):
    if not ranges:
        return "no text range"
    return ", ".join(f"{a}–{b}" for a, b in ranges)


def describe(found):
    rows = []
    for path in sorted(found)[:MAX_FILES_SHOWN]:
        info = found[path]
        kind = "" if info["kind"] in ("contents", "content") else f" ({esc(info['kind'])})"
        rows.append(f"{code(path)} lines {span(info['ranges'])}{kind}" if info["ranges"] else f"{code(path)}{kind or ' (no text range)'}")
    more = len(found) - MAX_FILES_SHOWN
    if more > 0:
        rows.append(f"…and {more} more file(s)")
    return rows


def render(result, prefix, mine=None, noun="pull request"):
    prs = {p["number"]: p for p in result["prs"]}
    name = result["base"]["name"]
    ref = lambda n: f"{prefix}{n}"
    pairs = [p for p in result["pairs"] if p["conflicts"]]
    base_hit = [p for p in result["prs"] if p["base_conflicts"]]
    involved = sorted({p["number"] for p in base_hit} | {n for p in pairs for n in (p["a"], p["b"])})
    focus = [p for p in result["prs"] if p["focus"] and not p["error"]]
    out = [MARKER, f"### Conflict matrix for open {noun}s", ""]
    if not result["prs"]:
        out.append(f"No open {noun}s to compare against `{esc(name)}`.")
    elif not involved:
        out.append(f"No conflicts among {len(focus)} checked {noun}(s) against `{esc(name)}` or each other.")
    else:
        out.append(f"{len(involved)} of {len(result['prs'])} {noun}(s) conflict with `{esc(name)}` "
                   f"or with another open {noun}. {len(pairs)} conflicting pair(s), {len(base_hit)} against the base branch.")
    if mine is not None:
        out += ["", f"**This {noun} ({ref(mine)})**"]
        me = prs.get(mine)
        if me is None or me["error"]:
            out.append(f"- Not compared: {esc(me['error']) if me else 'not an open ' + noun + ' on this base branch'}")
        else:
            if me["base_conflicts"]:
                out.append(f"- Conflicts with `{esc(name)}`:")
                out += [f"  - {row}" for row in describe(me["base_conflicts"])]
            for pair in pairs:
                if mine in (pair["a"], pair["b"]):
                    other = pair["b"] if pair["a"] == mine else pair["a"]
                    out.append(f"- Conflicts with {ref(other)} {esc(prs[other]['title'], 40)}:")
                    out += [f"  - {row}" for row in describe(pair["conflicts"])]
            if not me["base_conflicts"] and not any(mine in (p["a"], p["b"]) for p in pairs):
                out.append(f"- No conflicts with `{esc(name)}` or any other open {noun}.")
            if me["stacked_on"]:
                out.append(f"- Stacked on {', '.join(ref(n) for n in me['stacked_on'])}. Merge those first.")
    out += grid(result, involved, ref, pairs, name)
    if pairs or base_hit:
        out += ["", "<details><summary>Conflict details</summary>", ""]
        for p in base_hit:
            out.append(f"- **{ref(p['number'])}** {esc(p['title'], 40)} with `{esc(name)}`")
            out += [f"  - {row}" for row in describe(p["base_conflicts"])]
        for pair in pairs:
            a, b = prs[pair["a"]], prs[pair["b"]]
            out.append(f"- **{ref(a['number'])}** {esc(a['title'], 40)} with **{ref(b['number'])}** {esc(b['title'], 40)}")
            out += [f"  - {row}" for row in describe(pair["conflicts"])]
        out += ["", "Lines are the conflict-marker span in Git's preview of the merged file.", "", "</details>"]
    out += order_section(result, ref, prs, name)
    skipped = [p for p in result["prs"] if p["error"]]
    if skipped:
        out += ["", "Not compared: " + "; ".join(f"{ref(p['number'])} ({esc(p['error'], 80)})" for p in skipped)]
    if result.get("truncated"):
        out += ["", f"{result['truncated']} further open {noun}(s) were left out (limit reached)."]
    at = f" at `{result['base']['sha'][:7]}`" if result["base"]["sha"] else ""
    out += ["", f"<sub>Preview from Git merge-tree against `{esc(name)}`{at}. "
                f"No code from any {noun} was run. A clean preview covers the current inputs only. "
                f"Generated by swai.</sub>"]
    body = "\n".join(out)
    if len(body) > COMMENT_LIMIT:
        body = body[:COMMENT_LIMIT - 200].rsplit("\n", 1)[0] + "\n\n…truncated. See the workflow summary or JSON artifact for the full result.\n"
    return body


def grid(result, involved, ref, pairs, name):
    if len(involved) < 2 and not any(p["base_conflicts"] for p in result["prs"]):
        return []
    if len(involved) > MAX_GRID:
        return ["", f"Matrix omitted because {len(involved)} items conflict. See the details below."]
    prs = {p["number"]: p for p in result["prs"]}
    cell = {}
    for pair in pairs:
        cell[(pair["a"], pair["b"])] = cell[(pair["b"], pair["a"])] = len(pair["conflicts"])
    head = ["", f"| | `{esc(name)}` | " + " | ".join(ref(n) for n in involved) + " |",
            "|---|---|" + "---|" * len(involved)]
    for n in involved:
        base = prs[n]["base_conflicts"]
        row = [f"**{ref(n)}** {esc(prs[n]['title'], 28)}", f"❌ {len(base)}" if base else "·"]
        for m in involved:
            row.append("▪" if n == m else (f"❌ {cell[(n, m)]}" if (n, m) in cell else "·"))
        head.append("| " + " | ".join(row) + " |")
    return head + ["", "❌ n: conflicting files. · clean."]


def order_section(result, ref, prs, name):
    steps = result["order"]["steps"]
    if not steps or not any(p["status"] != "clean" for p in steps) and len(steps) < 2:
        return []
    lines = ["", "**Suggested merge order**", ""]
    for i, step in enumerate(steps, 1):
        pr = prs[step["pr"]]
        if step["status"] == "clean":
            note = "merges cleanly"
        elif step["status"] == "base":
            note = f"conflicts with `{esc(name)}` already. Rebase onto it before merging"
        elif step["blocked_by"]:
            note = "rebase after " + ", ".join(ref(n) for n in step["blocked_by"]) + " lands"
        else:
            note = "conflicts once earlier merges land. Rebase then"
        lines.append(f"{i}. {ref(step['pr'])} {esc(pr['title'], 40)}: {note}")
    order = result["order"]
    lines += ["", f"This order merges {order['clean']} of {order['total']} cleanly in sequence. "
                  f"Merging by number merges {order['naive_clean']} of {order['total']} cleanly."]
    return lines


# ------------------------------------------------------------------ comments

def trigger_number(provider):
    path = os.environ.get("GITHUB_EVENT_PATH")
    if provider.name == "github" and path and os.path.isfile(path):
        try:
            event = json.load(open(path, encoding="utf-8"))
            return (event.get("pull_request") or {}).get("number")
        except (OSError, ValueError):
            return None
    if provider.name == "gitlab" and os.environ.get("CI_MERGE_REQUEST_IID", "").isdigit():
        return int(os.environ["CI_MERGE_REQUEST_IID"])
    return None


def upsert(provider, number, body):
    existing = [n for n in provider.notes(number) if MARKER in n["body"]]
    existing.sort(key=lambda n: not n["bot"])
    for note in existing:
        if note["body"] == body:
            return "unchanged"
        try:
            provider.edit(number, note["id"], body)
            return "updated"
        except Failure:
            continue
    provider.post(number, body)
    return "created"


def involved_numbers(result):
    found = {p["number"] for p in result["prs"] if p["base_conflicts"]}
    for pair in result["pairs"]:
        if pair["conflicts"]:
            found |= {pair["a"], pair["b"]}
    return found


def post_comments(args, provider, result):
    trigger = args.pr or trigger_number(provider)
    mode = args.comment_on
    if mode == "auto":
        mode = "triggering" if trigger else "conflicting"
    if mode == "none":
        return []
    focus = {p["number"] for p in result["prs"] if p["focus"] and not p["error"]}
    if mode == "issue":
        targets = [args.tracking_issue]
    elif mode == "triggering":
        targets = [trigger] if trigger in focus else []
    else:
        targets = sorted(focus)
    involved = involved_numbers(result)
    done = []
    for number in targets:
        if not number:
            continue
        mine = number if number in {p["number"] for p in result["prs"]} else None
        has_conflict = mine in involved if mode != "issue" else bool(involved)
        body = render(result, provider.prefix, mine if mode != "issue" else None, provider.noun)
        if args.comment_when == "conflicts" and not has_conflict:
            existing = [n for n in provider.notes(number) if MARKER in n["body"]]
            if not existing:
                continue
        try:
            done.append((number, upsert(provider, number, body)))
        except Failure as e:
            print(f"swai-prs: could not comment on {provider.prefix}{number}: {e}", file=sys.stderr)
            done.append((number, "failed"))
    return done


# ----------------------------------------------------------------------- main

def split(value):
    return [v.strip() for v in re.split(r"[,\n]", value or "") if v.strip()]


def build_parser():
    p = argparse.ArgumentParser(prog="swai_prs.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--provider", choices=["auto", "github", "gitlab", "local"], default="auto")
    p.add_argument("--repo", help="existing checkout whose objects speed up the fetch")
    p.add_argument("--remote", help="fetch URL or path (default: the hosting service)")
    p.add_argument("--prs-file", help="JSON list of PRs instead of an API (provider local)")
    p.add_argument("--base", help="base branch (default: the repository default branch)")
    p.add_argument("--labels", default="", help="focus PRs with any of these labels (comma list, globs allowed)")
    p.add_argument("--authors", default="", help="focus PRs by any of these authors (comma list, globs allowed)")
    p.add_argument("--exclude-labels", default="", help="ignore PRs with these labels")
    p.add_argument("--exclude-authors", default="", help="ignore PRs by these authors")
    p.add_argument("--include-drafts", choices=["true", "false"], default="true")
    p.add_argument("--max-prs", type=int, default=40, help="most PRs to compare (default: 40)")
    p.add_argument("--jobs", type=int, default=6, help="parallel merge previews (default: 6)")
    p.add_argument("--comment-on", choices=["auto", "triggering", "conflicting", "issue", "none"], default="auto")
    p.add_argument("--comment-when", choices=["conflicts", "always"], default="conflicts")
    p.add_argument("--tracking-issue", type=int, help="issue or PR number for --comment-on issue")
    p.add_argument("--pr", type=int, help="the triggering PR number (default: read from the CI event)")
    p.add_argument("--no-auth", action="store_true", help="fetch without credentials")
    p.add_argument("--json", dest="json_out", metavar="FILE", help="write the full result as JSON")
    p.add_argument("--markdown", dest="markdown_out", metavar="FILE", help="write the matrix comment as Markdown")
    p.add_argument("--dry-run", action="store_true", help="print the matrix and post nothing")
    p.add_argument("--check", action="store_true", help="exit 2 if the triggering PR (or any focus PR) conflicts")
    p.add_argument("--version", action="version", version="swai-pr-matrix 0.1.0")
    return p


def make_provider(args):
    env = os.environ
    kind = args.provider
    if kind == "auto":
        kind = "github" if env.get("GITHUB_ACTIONS") else "gitlab" if env.get("GITLAB_CI") else "local" if args.prs_file else ""
    if kind == "github":
        repo = env.get("GITHUB_REPOSITORY")
        if not repo:
            raise Failure("GITHUB_REPOSITORY is not set")
        return GitHub(repo, env.get("GITHUB_TOKEN") or env.get("GH_TOKEN", ""),
                      env.get("GITHUB_API_URL", "https://api.github.com"),
                      env.get("GITHUB_SERVER_URL", "https://github.com"))
    if kind == "gitlab":
        project = env.get("CI_PROJECT_ID")
        if not project:
            raise Failure("CI_PROJECT_ID is not set")
        return GitLab(project, env.get("GITLAB_TOKEN", ""), env.get("CI_API_V4_URL", "https://gitlab.com/api/v4"),
                      env.get("CI_SERVER_URL", "https://gitlab.com"), env.get("CI_JOB_TOKEN"))
    if kind == "local":
        if not (args.prs_file and args.remote):
            raise Failure("--provider local needs --prs-file and --remote")
        return LocalFile(args.prs_file, args.remote)
    raise Failure("cannot detect the hosting service. Use --provider")


def preflight():
    version = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout
    found = re.search(r"(\d+)\.(\d+)", version)
    if not found or tuple(map(int, found.groups())) < (2, 38):
        raise Failure(f"Git 2.38 or newer is required for merge-tree --write-tree ({version.strip() or 'git not found'})")


def write_outputs(args, result, comments):
    out = os.environ.get("GITHUB_OUTPUT")
    pairs = sum(1 for p in result["pairs"] if p["conflicts"])
    base = sum(1 for p in result["prs"] if p["base_conflicts"])
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"conflicts={pairs + base}\n")
            f.write("order=" + ",".join(str(s["pr"]) for s in result["order"]["steps"]) + "\n")
            if args.json_out:
                f.write(f"json-path={os.path.abspath(args.json_out)}\n")
    return pairs + base


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.include_drafts = args.include_drafts == "true"
    for name in ("labels", "authors", "exclude_labels", "exclude_authors"):
        setattr(args, name, split(getattr(args, name)))
    try:
        preflight()
        provider = make_provider(args)
        args.base = args.base or provider.default_branch()
        prs = select(list(provider.list_open()), args)
        truncated = max(0, len(prs) - args.max_prs)
        prs = prs[:args.max_prs]
        with tempfile.TemporaryDirectory(prefix="swai-prs-") as folder:
            from pathlib import Path
            result = run_analysis(args, provider, prs, Path(folder)) if prs else dict(
                version=1, provider=provider.name, base=dict(name=args.base, sha=""), prs=[], pairs=[],
                order=dict(steps=[], clean=0, total=0, naive_clean=0), truncated=0)
        result["truncated"] = truncated
        body = render(result, provider.prefix, None, provider.noun)
        if args.json_out:
            with open(args.json_out, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=1, sort_keys=True)
        if args.markdown_out:
            with open(args.markdown_out, "w", encoding="utf-8") as f:
                f.write(body + "\n")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(body + "\n")
        comments = []
        if args.dry_run:
            print(body)
        else:
            if args.comment_on == "issue" and not args.tracking_issue:
                raise Failure("--comment-on issue needs --tracking-issue")
            comments = post_comments(args, provider, result)
            for number, state in comments:
                print(f"swai-prs: {provider.prefix}{number} comment {state}")
        total = write_outputs(args, result, comments)
        print(f"swai-prs: {len(result['prs'])} {provider.noun}(s) compared, {total} conflict(s)")
        if args.check:
            trigger = args.pr or trigger_number(provider)
            watched = {trigger} if trigger else {p["number"] for p in result["prs"] if p["focus"]}
            if watched & involved_numbers(result):
                return 2
        return 0
    except Failure as e:
        print(f"swai-prs: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
