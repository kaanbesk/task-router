# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Report them privately through GitHub: **Security → Report a vulnerability** on this repository ([private vulnerability reporting](https://github.com/kaanbesk/task-router/security/advisories/new)).

Include what you found, how to reproduce it, and the version (`.claude-plugin/plugin.json`). You will get a reply as soon as possible, and a fix or a plan within two weeks for confirmed issues.

## Scope

Of particular interest:

- Any way task-router could pass a permission-bypass flag to Codex or Antigravity, or let a read-only worker edit files.
- Any way task-router could read, store or send credentials.
- Any network request made by task-router itself.
- Task text or file contents ending up somewhere other than the tool the task was routed to and the local reports folder.

What happens inside Codex CLI, Antigravity CLI or Claude after a task is handed to them is governed by those tools and their providers.

## Supported versions

Only the latest release receives fixes.
