# Contributing

Thanks for helping. Please open an issue or discussion before starting a large change.

## Setup

swai needs Python 3.10 or newer and Git. Run the tests from the repository root:

```bash
python3 -m pip install PyYAML tree-sitter tree-sitter-python
python3 -m unittest -v
```

`tree-sitter` is optional. Without it the symbol tests are skipped. `test_preview.py` is the portable file that CI also runs on macOS and Windows, so keep it free of Linux-only assumptions: no reflinks, no `/proc`, and no file names Windows cannot hold. To repeat the early-warning measurements on public repositories run `experiments/public_replay.sh`.

Some replay checks need an XFS or Btrfs volume and skip or report otherwise. Say what you could and could not run in your pull request.

## Style

- Match the surrounding code. The tools use the standard library only, apart from the optional PyYAML use in tests.
- Keep error messages short and say what to do next.
- Add or update a test with every behaviour change.

## Pull requests

- Make one change per pull request.
- Fill in the pull request template: what and why, tests run, platform tested.
- Update the docs and `CHANGELOG.md` when users will notice the change.
- Never include backup archives, `.env` files or other secrets.

## License

swai is under the [Apache License 2.0](LICENSE). By submitting a contribution you agree it is licensed under Apache-2.0, as described in section 5 of that license, and you confirm you have the right to submit it. Say so by signing off your commits with `git commit -s`, which adds a `Signed-off-by` line with your name and email.

## Security

Do not report vulnerabilities in public issues. See [SECURITY.md](SECURITY.md).
