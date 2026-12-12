# Contributing

Thanks for helping improve task-router. Issues and pull requests are welcome.

## Before you open a pull request

1. Open an issue first for anything larger than a small fix, so we can agree on the approach.
2. Keep the routing rule intact: **fit first, then value**. A change that makes a valuable tool a last resort, or that spends it on small tasks, needs a strong reason.
3. Stay within the project's limits:
   - Python 3.10+ and the standard library only. No dependencies.
   - No network requests from task-router itself.
   - Never pass permission-bypass flags to Codex or Antigravity.
   - Never read, ask for or store API keys or tokens.
   - All user-facing text in English.

## Development

```
git clone https://github.com/kaanbesk/task-router
cd task-router
py -3 -m unittest discover -s tests -v    # or: python3 -m unittest discover -s tests -v
claude plugin validate .
claude --plugin-dir .                     # try the plugin in a Claude Code session
```

- Write a failing test first, then the fix. Tests must not call real models: mock `subprocess` for `agy` and `codex`.
- Routing logic lives in `task_router/route.py` and is pure; most behavior changes belong there, with a table-style test in `tests/test_route.py`.
- Keep `scripts/task-router` and `hooks/hooks.json` simple. The plugin directory checks that hook and script paths are written from `${CLAUDE_PLUGIN_ROOT}` with no other variables.
- Add a line to `CHANGELOG.md` under an "Unreleased" heading.

## Reporting bugs

Use the bug report template. Include the output of:

```
bash scripts/task-router detect
bash scripts/task-router route --explain --kind <kind> --level <level> --dir . --task task.txt
```

Remove anything private from the output first.

For security issues, see [SECURITY.md](SECURITY.md) instead of opening a public issue.
