# Homebrew formula for swai

`brew install twest0001/swai/swai` installs the released `swai.pyz` and `swai-store.pyz` (the storage add-on, a second file of the same release) with Homebrew's Python and Git, and puts `swai` and `swai-store` on your `PATH`. It works on macOS and Linux.

```bash
brew install twest0001/swai/swai    # taps https://github.com/twest0001/homebrew-swai and trusts this formula
swai --version
```

Homebrew 6 ignores formulae from taps you have not trusted. Installing by the full name `twest0001/swai/swai` trusts that one formula. If you tap first and install by the short name `swai`, run `brew trust --formula twest0001/swai/swai` before `brew install swai`.

`swai store ...` and `swai-store ...` are the same command: the `swai` wrapper tells `swai.pyz`, which has no storage code, where `swai-store` is. Symbol-level warnings (`--symbols`) need `tree-sitter`, which the formula does not install. Use `python -m pip install 'swai-worktree[symbols]'` in a virtual environment if you want them.

## For maintainers

The formula in this folder is a template with a placeholder checksum. Each release renders the real one, so never install straight from this folder.

**One time.** Create the public repository `https://github.com/twest0001/homebrew-swai`. The name must start with `homebrew-`, and the formula goes in `Formula/swai.rb` at the top of the repository. Copy this README there as `README.md`.

**Every release.**

1. Publish the draft release first. The formula downloads `swai.pyz` from it, and draft assets cannot be downloaded without a login.
2. Download `swai.rb` from the release assets. Or render it yourself from the release's checksums: `python tools/update_formula.py vX.Y.Z SHA256SUMS > swai.rb`.
3. Commit it to the tap as `Formula/swai.rb`, then check it on a Mac:

   ```bash
   brew tap twest0001/swai
   brew trust --formula twest0001/swai/swai
   brew audit --strict --online twest0001/swai/swai
   brew install --build-from-source twest0001/swai/swai
   brew test twest0001/swai/swai
   ```

Release candidates (`vX.Y.Z-rc.N`) get no formula. CI builds the formula from source on macOS for every push (the `homebrew` job). It uses a local tap and the zipapp built in the job, so it can run before any release exists.

The formula needs Python 3.10 or newer. It has one `resource` block for `swai-store.pyz`; `tools/update_formula.py` fills in both checksums from `SHA256SUMS`. It names one Homebrew Python (`python@3.13`). When Homebrew retires that version, change the three places in `Formula/swai.rb` that mention it.
