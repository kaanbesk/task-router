# Changelog

All notable changes to this project are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-12

First public release.

### Added

- `/task-router:route-setup`: detects Claude, Codex CLI and Antigravity CLI, then asks per tool whether to use it, how valuable its usage is (`plentiful` / `valuable`) and what it is good at; saves the answers.
- `/task-router:route`: routes a task by "fit first, then value", runs the chosen worker read-only unless edits are needed, and reports back. Delegates to the current Claude session when Claude is the best fit.
- `--explain` mode: shows the choice and the reason for every option without running anything.
- Result checks: exit code, empty report, error markers and an optional test command; review by a stronger model (one level up, different tool when possible) for medium and harder tasks by default.
- Quota-reset awareness: a valuable tool whose usage window resets within 24 hours with at least 50% unused is used freely.
- Session-start check that reports only when setup is missing or a tool appeared or disappeared.

[0.1.0]: https://github.com/kaanbesk/task-router/releases/tag/v0.1.0
