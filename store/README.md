# swai-store

The storage add-on for [swai](https://github.com/twest0001/swai): verified backups, restore, copy-on-write clones and dedupe for Git checkouts. The `swai` package (`swai-worktree` on PyPI) carries the conflict preview, claims, hooks and MCP server and does not contain this code. When `swai-store` is installed in the same environment, `swai store ...`, the older `swai backup`, `swai restore`, `swai clone`, `swai dedupe` and `swai warm --apply` use it.

```sh
swai-store backup
swai-store restore ARCHIVE NEW_DIRECTORY --apply
```

Backups include ignored files such as `.env`: keep the backup directory private. See the [storage guide](https://github.com/twest0001/swai/blob/main/docs/STORAGE.md).
