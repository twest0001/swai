"""Write the GitHub release body for one version: highlights, install lines and checksums.

    python tools/release_notes.py v0.1.7 dist/SHA256SUMS > notes.md

The notes come from the matching "## 0.1.7" section of CHANGELOG.md, so the release page
never repeats the whole history. A release candidate tag such as v0.1.7-rc.1 uses 0.1.7.
"""
import argparse
from pathlib import Path
import re
import sys

REPO = "https://github.com/twest0001/swai"


def section(changelog, version):
    """Bullet lines of the changelog section for a version, without the heading."""
    lines = changelog.splitlines()
    try:
        start = lines.index(f"## {version}") + 1
    except ValueError:
        raise ValueError(f"CHANGELOG.md has no section for {version}") from None
    body = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        body.append(line)
    bullets = [line[2:].strip() for line in body if line.startswith("- ")]
    intro = " ".join(line.strip() for line in body if line.strip() and not line.startswith("- "))
    if not bullets:
        raise ValueError(f"the {version} section has no bullet points")
    return intro, bullets


def notes(changelog, tag, checksums):
    version = re.sub(r"^v|-rc[.]\d+$", "", tag)
    intro, bullets = section(changelog, version)
    parts = [f"## swai {version}", ""]
    if intro:
        parts += [intro, ""]
    parts += ["### Highlights", ""] + [f"- {item}" for item in bullets[:4]]
    if bullets[4:]:
        parts += ["", "### Also in this release", ""] + [f"- {item}" for item in bullets[4:]]
    parts += [
        "", "### Install", "",
        "- Linux or macOS: download the `swai-linux-*` or `swai-macos-*` file for your CPU, run "
        "`chmod +x` on it and rename it to `swai`.",
        "- Windows: download `swai-windows-x86_64.exe`.",
        f"- Python 3.10 or newer: `python -m pip install swai-worktree=={version}` "
        f"or the attached `swai_worktree-{version}-py3-none-any.whl`, or run `python swai.pyz`. "
        "Backups, restore, clones and dedupe are the separate `swai-store` add-on: "
        f"`swai-store.pyz` or `swai_store-{version}-py3-none-any.whl` (it needs `swai-worktree` of the same version).",
        "- Git must be installed. Check every download against the checksums below.",
        "", "### Checksums (SHA-256)", "", "```", checksums.strip(), "```",
        "", f"Full history: [CHANGELOG.md]({REPO}/blob/main/CHANGELOG.md)", ""]
    return "\n".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("tag", help="release tag, such as v0.1.7")
    parser.add_argument("checksums", type=Path, help="the SHA256SUMS file")
    parser.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    args = parser.parse_args()
    try:
        sys.stdout.write(notes(args.changelog.read_text(encoding="utf-8"), args.tag,
                               args.checksums.read_text(encoding="utf-8")))
    except (OSError, ValueError) as problem:
        sys.exit(f"release_notes: {problem}")


if __name__ == "__main__":
    main()
