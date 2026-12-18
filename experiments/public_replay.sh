#!/usr/bin/env bash
# Rerun the early-warning replay on three public repositories with real merge history.
#
#   experiments/public_replay.sh [CACHE_DIR] [MERGES]
#
# Needs Git 2.38 or newer and Python 3.10 or newer. For the symbol rows also install tree-sitter:
#   python3 -m pip install tree-sitter tree-sitter-c tree-sitter-python
# The first run clones about 1 GB into CACHE_DIR (default ~/.cache/swai-replay). The replay never
# writes to those clones except for Git objects, and it needs no network after the clone.
# Each tip below is the exact revision used for the published numbers, so a rerun picks the same merges.
set -euo pipefail
cd "$(dirname "$0")/.."
cache=${1:-${SWAI_REPLAY_CACHE:-$HOME/.cache/swai-replay}}
merges=${2:-300}
mkdir -p "$cache"
replay() {
    local url=$1 tip=$2
    python3 experiments/inprogress_replay.py "$url" --tip "$tip" --merges "$merges" --cache "$cache"
}
replay https://github.com/git/git 2b8f67cf026274450a444a363100d33b45040298
replay https://github.com/python/cpython 2682b9f7545a0862e66ad4f7de83d7741dabca94
replay https://github.com/emacs-mirror/emacs 18e2853b7df2c0f18eb6e5bc56b03af3943735d7
