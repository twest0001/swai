#!/usr/bin/env bash
set -euo pipefail

swai=$(cd "$(dirname "$0")/../.." && pwd)/swai
swai=${SWAI_BIN:-$swai}
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
(
cd -P "$scratch"
export HOME="$PWD" TMPDIR="$PWD" SWAI_BACKUP_DIR="$PWD/backups" SWAI_RCLONE_REMOTE=""
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_EDITOR=true
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR

git init -qb main main
git -C main config user.name Demo
git -C main config user.email example.invalid
echo 'def label(text):
    return text' > main/todo.py
echo 'from todo import label
print(label("buy milk"))' > main/app.py
echo 'buy milk' > main/sample.txt
echo 'Tiny todo list' > main/README.md
echo '__pycache__/' > main/.gitignore
python3 - <<'PY'
from pathlib import Path
assets = Path("main/assets")
assets.mkdir()
data = bytes(range(256)) * 4096
for i in range(50):
    (assets / f"{i}.bin").write_bytes(data)
PY
git -C main add .
git -C main commit -qm 'Start todo list'
for agent in A B C; do
    git -C main worktree add -q -b "$agent" "../$agent"
done

free_space() {
    [[ $(uname) != Linux ]] || sync -f .
    python3 -c 'import shutil; print(shutil.disk_usage(".").free // 2**20, "MiB")'
}

fs=$(findmnt -no FSTYPE -T . 2>/dev/null || echo unsupported)
sharing="skipped on $fs"
if [[ $(uname) == Darwin ]]; then
    # APFS clones into a fresh checkout after a verified backup.
    echo "Filesystem free before: $(free_space)"
    "$swai" store -C main clone cloned --apply | tee storage.log
    echo "Filesystem free after:  $(free_space)"
    if grep -Fq 'Cloned and verified 50 file(s)' storage.log; then
        sharing="cloned on APFS"
    else
        sharing="independent copies on macOS"
    fi
elif [[ $(uname -m) == x86_64 && $fs =~ ^(xfs|btrfs)$ ]] &&
     cp --reflink=always main/assets/0.bin probe 2>/dev/null; then
    rm probe
    echo "Filesystem free before: $(free_space)"
    # dedupe --apply verifies a backup of each checkout before sharing.
    "$swai" store -C main dedupe A B C --apply | tee storage.log
    echo "Backup allocation (KiB): $(du -sk backups | cut -f1)"
    echo "Filesystem free after:  $(free_space)"
    grep -Fq '157286400 kernel-matched bytes' storage.log
    "$swai" store -C main dedupe A B C --apply | tee second.log
    grep -Eq '(^| )0 kernel-matched bytes' second.log
    sharing="shared on $fs"
else
    echo "Storage sharing skipped on $fs (requires x86_64 and XFS or Btrfs reflinks)."
fi

echo 'def label(text):
    return text.strip()' > A/todo.py
echo 'def label(text):
    return text.upper()' > B/todo.py
echo 'Run python3 app.py to print a task.' >> C/README.md

archive=$("$swai" store -C B backup)
git -C B restore todo.py
"$swai" store restore "$archive" recovered --apply
grep -Fq 'return text.upper()' recovered/todo.py
cp recovered/todo.py B/todo.py
echo "B recovered: $(tail -1 B/todo.py)"

# Commit locally so each peer has a revision the other can preview.
for agent in A B C; do
    git -C "$agent" commit -qam "Edit from $agent"
done
preview() {
    echo "$1 against $2"
    result=$("$swai" -C "$1" overlap --precise --target "$2")
    echo "$result"
    grep -q "^$3 conflicting path" <<< "$result"
    if [[ $3 == 1 ]]; then
        grep -Eq "^Conflict 'todo[.]py' +[0-9]+-[0-9]+" <<< "$result"
    fi
}
preview A B 1
preview B A 1
preview C A 0
preview C B 0

echo 'Merge the independent change first, then A. Rebase B last.'
git -C main merge -q --ff-only C
git -C main merge -q --no-edit A
if git -C B rebase main >rebase.log 2>&1 ||
   [[ $(git -C B diff --name-only --diff-filter=U) != todo.py ]]; then
    cat rebase.log >&2
    exit 1
fi
echo 'def label(text):
    return text.strip().upper()' > B/todo.py
git -C B add todo.py
git -C B rebase --continue
preview B main 0
git -C main merge -q --ff-only B
(cd main && python3 -B -c 'from todo import label; assert label(" buy milk ") == "BUY MILK"')
cmp main/README.md C/README.md
[[ -z $(git -C main status --porcelain) ]]

echo "Check       Result
A and B     conflict in todo.py
C           clean against both
B edit      restored
Storage     $sharing
Merge       C -> A -> rebased B
main        clean, checks passed"
)
