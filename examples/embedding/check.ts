// Call swai from an orchestrator: before it starts an agent, and before it marks the agent's work ready.
//
//   node check.ts before REPO PATH [START-END]   (Node 22.18 or newer runs .ts files directly)
//   node check.ts ready REPO [TARGET]
//
// Exit codes of this script: 0 go ahead, 2 stop and look at the report, 1 swai could not answer.
import { spawnSync } from "node:child_process";

const SWAI = process.env.SWAI ?? "swai";
const SCHEMA = 1;

interface Report {
  schema: number;
  vcs: "git" | "jj";
  paths?: string[];
  peers?: unknown[];
  locks?: unknown[];
  claims?: unknown[];
}

function ask(...args: string[]): { code: number; report: Report } {
  const done = spawnSync(SWAI, [...args, "--json"], { encoding: "utf8", timeout: 300_000 });
  if (done.status === null || done.status === 1 || !done.stdout.trim()) {
    throw new Error(done.stderr.trim() || "swai gave no answer");
  }
  const lines = done.stdout.trim().split("\n");
  const report: Report = JSON.parse(lines[lines.length - 1]);
  if (report.schema !== SCHEMA) {
    // A newer schema: read docs/JSON.md again before trusting any field.
    throw new Error(`unknown swai JSON schema ${report.schema}`);
  }
  return { code: done.status, report };
}

// Before an agent edits PATH: not ok when a peer, a claim or a lock is in the way.
export function beforeWrite(repo: string, path: string, lines?: string) {
  const { code, report } = ask("-C", repo, "before-write", path, "--check", ...(lines ? ["--lines", lines] : []));
  return { ok: code === 0, peers: report.peers, locks: report.locks, claims: report.claims };
}

// Before the agent's work is marked ready: previews the merge into TARGET.
export function ready(repo: string, target = "main") {
  const { code, report } = ask("-C", repo, "overlap", "--target", target, "--peer", "--precise", "--check");
  return { ok: code === 0, conflicts: report.paths };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const [mode, repo, ...rest] = process.argv.slice(2);
  try {
    const result = mode === "before" ? beforeWrite(repo, rest[0], rest[1]) : ready(repo, rest[0]);
    console.log(JSON.stringify(result));
    process.exit(result.ok ? 0 : 2);
  } catch (error) {
    console.error(`swai could not answer: ${(error as Error).message}`);
    process.exit(1);
  }
}
