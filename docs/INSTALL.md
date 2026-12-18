# Install and platforms

## Install

| System | Artifact | Run |
|---|---|---|
| Linux x86-64 or ARM64 | `swai-linux-x86_64` or `swai-linux-arm64` | Rename to `swai`, then `chmod +x swai` and `./swai --version` |
| macOS Apple silicon or Intel | `swai-macos-arm64` or `swai-macos-x86_64` | Rename to `swai`, then `chmod +x swai` and `./swai --version` |
| Windows x86-64 | `swai-windows-x86_64.exe` | Rename to `swai.exe` and run `.\swai.exe --version` in PowerShell |
| macOS or Linux with Homebrew | the `swai.pyz` release asset, via the tap | `brew install twest0001/swai/swai` |
| Python 3.10+ | `swai.pyz` or the wheel | `python swai.pyz --version` or `python -m pip install swai-worktree` |

Homebrew installs the release `swai.pyz` with Homebrew's Python and Git and checks its checksum. It installs both `swai` and `swai-store`, from two release files (`swai.pyz` and `swai-store.pyz`). The formula lives in [packaging/homebrew](packaging/homebrew); each release also carries it as the `swai.rb` asset. Compare a download with `SHA256SUMS` before use. Git must be installed separately, except with Homebrew. Install from PyPI with `pip install swai-worktree` (in a virtual environment or with `pipx install swai-worktree`). The PyPI name is `swai-worktree`; the command stays `swai`. Do not run `pip install swai`: that is a different package on PyPI that installs a command with the same name. The `swai-worktree` wheel, the zipapp and the native programs carry the preview, claims, hooks and MCP server and **no storage code**: backups, restore, clones and dedupe are the separate `swai-store` add-on (the `swai_store-VERSION` wheel and `swai-store.pyz` of each release, installed next to `swai`). Without it, `swai backup` and the other storage commands print what to install and exit 1. For a source install run `python -m pip install .` inside a virtual environment. The standalone script embeds the [agent guide](AGENTS.md), and `swai init` works without adjacent files.

From source, keep `swai-agent` beside `swai` (and `swai-store` with `swai-archive` for the storage commands), run it from a checkout or select one with `-C`, and on Windows use `python swai`. Python 3.10 or newer and Git with `merge-tree --write-tree` support are required.

## Verify a download

Each release has `SHA256SUMS` (compare with `sha256sum -c SHA256SUMS`) and a signed build provenance attestation for every file, made by the release workflow with GitHub's artifact attestations. Check that a file was built by this repository's workflow:

```sh
gh attestation verify swai-linux-x86_64 --repo twest0001/swai
```

Releases before the one that added attestations (0.2.0) have only the checksums.

## Platforms

| Platform | Preview commands, hooks and MCP | Storage add-on |
|---|---|---|
| Linux x86-64 | Full unit suite in CI (Python 3.10 to 3.12) | `backup`, `restore`, `clone`; `dedupe --apply` on XFS or Btrfs with reflinks |
| Linux ARM64 | Release build smoke-tested on an ARM runner | `backup`, `restore`; no in-place `dedupe --apply` |
| macOS (Apple silicon, Intel) | Portable preview tests run in CI on macOS; release builds smoke-tested on both CPUs | `backup`, `restore`; `clone` on APFS is experimental; no `dedupe` |
| Windows x86-64 | Portable preview tests run in CI on Windows; release build smoke-tested | `backup`, `restore`; `clone` on ReFS or a Dev Drive is experimental; no `dedupe` |

The conflict preview needs no reflinks and works on any filesystem Git runs on. **Storage features that share disk blocks are Linux-first.** See the [CI workflow](.github/workflows/ci.yml) for exactly what runs where. Btrfs has no independent verification.
