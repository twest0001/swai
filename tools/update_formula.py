"""Render the Homebrew formula for one release.

    python tools/update_formula.py v0.1.7 dist/SHA256SUMS > swai.rb

The checked-in formula under packaging/homebrew is a template. This sets its url and
sha256 from the release tag and the SHA256SUMS file next to the release assets, and prints
the result (or writes it with --out). Only final tags such as v0.1.7 are accepted.
Use --url to point at a local swai.pyz when testing an install before a release exists.
"""
import argparse
from pathlib import Path
import re
import sys

REPO = "https://github.com/twest0001/swai"
TEMPLATE = Path(__file__).resolve().parents[1]/"packaging/homebrew/Formula/swai.rb"
ASSET = "swai.pyz"


def checksum(sums, asset=ASSET):
    """The SHA-256 of one asset from `sha256sum` output."""
    found = []
    for line in sums.splitlines():
        match = re.fullmatch(r"(\S+) [ *](.+)", line)
        if match and match[2] == asset:
            found.append(match[1].lower())
    if len(found) != 1 or not re.fullmatch(r"[0-9a-f]{64}", found[0]):
        raise ValueError(f"expected exactly one valid SHA-256 for {asset}")
    return found[0]


def render(template, tag, sums, url=None):
    if not re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+", tag):
        raise ValueError("expected a final release tag such as v0.1.7, not a candidate")
    url = url or f"{REPO}/releases/download/{tag}/{ASSET}"
    if '"' in url or "\n" in url or "\\" in url or "#" in url:
        raise ValueError("unsafe url")
    for pattern, value in ((r'^  url "[^"\n]*"$', f'  url "{url}"'),
                           (r'^  sha256 "[0-9a-f]{64}"$', f'  sha256 "{checksum(sums)}"')):
        template, count = re.subn(pattern, lambda _: value, template, flags=re.M)
        if count != 1:
            raise ValueError("the template must hold exactly one url and one sha256 line")
    return template


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tag", help="release tag, for example v0.1.7")
    parser.add_argument("checksums", type=Path, help="SHA256SUMS from the release")
    parser.add_argument("--template", type=Path, default=TEMPLATE)
    parser.add_argument("--url", help="download URL instead of the release asset (local testing)")
    parser.add_argument("--out", type=Path, help="write here instead of standard output")
    args = parser.parse_args(argv)
    try:
        text = render(args.template.read_text(encoding="utf-8"), args.tag,
                      args.checksums.read_text(encoding="utf-8"), args.url)
    except (OSError, ValueError) as exc:
        sys.exit(f"update_formula: {exc}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
