# task-router

A Claude Code plugin that sends each task to the tool that fits it best — **Claude**, **Codex CLI** or **Antigravity CLI (`agy`)** — based on what you told it once: which tools you use, how valuable each one's usage is to you, and what each is good at.

It is built around one rule: **fit first, then value.**

- A tool you marked **valuable** is used where it is the right tool (for example Claude for code, if that is what you chose). It is *not* a last resort, and it is not held back when it is the best fit.
- It is not spent on small tasks or on work another tool does better.
- Usage floors only stop a tool from running dry mid-task; they never make work wait.
- If a valuable tool's usage window resets soon and most of it is still unused, it is used freely until the reset — saving usage that is about to expire is not saving.

## Requirements

- **Claude Code** with plugin support (this plugin runs inside it).
- **Python 3.10 or newer**, available as `py -3` (Windows) or `python3`. Standard library only; nothing is installed.
- **Windows 10/11** for this version. Other systems are not supported yet.
- **Optional — Antigravity CLI (`agy`)**: installed, on PATH and signed in, if you want tasks routed to it.
- **Optional — Codex CLI (`codex`)**: installed, on PATH and signed in, if you want tasks routed to it.
- **Optional — Git**, for listing changed files after a task.

### What this plugin does not do

- It never asks for, reads or stores API keys or tokens. Usage limits are read only through each CLI's own commands and local usage records (`agy usage`; Codex's local session logs).
- It never routes a task unless you run `/task-router:route`.
- It never calls Claude by itself; when Claude is the best fit, it tells your current session to do the work.
- It never passes permission-bypass flags to Codex or Antigravity. Workers are read-only unless the task needs edits, and then only in the project folder.

### Where it writes

- Your setup choices: `~/.claude/task-router/config.json`.
- Task reports and logs: `~/.claude/task-router/runs/` and `~/.claude/task-router/log.jsonl` (the log never contains task text).

## Install

In Claude Code:

```
/plugin marketplace add kaanbesk/task-router
/plugin install task-router@task-router
```

Then start a new session and run:

```
/task-router:route-setup
```

Setup shows the requirements, detects which tools are installed and signed in, and asks you per tool: use it or not, `plentiful` or `valuable`, and what it should be used for. Your answers are saved; run setup again any time to change them.

## Use

```
/task-router:route --explain fix the failing date parser test
```

Shows which tool and model would be picked and why, and why every other option was ruled out. Nothing runs and no usage is spent.

```
/task-router:route fix the failing date parser test
```

Claude classifies the task (kind and level), `task-router` picks the worker, runs it, and checks the result:

1. **Mechanical checks** on every task: exit code, empty report, quota or auth error markers, and your test command if one applies.
2. **Review by a stronger model**: one level above the worker (simple → medium, medium → high), from a different tool when possible, read-only. By default this runs for medium and harder tasks, and for simple tasks only when the checks found a problem. You choose the policy in setup.

Fixes are decided in your Claude session; the worker is never looped automatically.

### Kinds and levels

| Kind | For |
|---|---|
| `code` | writing, fixing, refactoring and testing code |
| `research` | reading, searching, comparing, summarizing |
| `writing` | docs, reports, copy |
| `visual` | images, UI look, diagrams |
| `architecture` | design decisions and hard bugs |

Levels: `simple`, `medium`, `high`, `long`.

### Session start

At the start of each session the plugin quietly checks which tools are installed. It prints one line only when setup is missing or a tool appeared or disappeared.

## Command line

The skills run `scripts/task-router` from the plugin folder (a small bash launcher that finds Python 3.10+). You can run it yourself from a clone of this repository:

```
bash scripts/task-router detect          # what is installed and signed in
bash scripts/task-router quota           # current usage per tool
bash scripts/task-router show-config     # your saved setup
bash scripts/task-router route --explain --kind code --level simple --dir . --task task.txt
```

Without bash: `python -m task_router <command>` from the repository root.

Exit codes for `route` and `review`: `0` done, `2` worker failed, `3` nothing available or setup missing, `10` Claude should do it (a `DELEGATE` line names the model).

## Known limitations

- Tested on Windows 11 with Python 3.14. The code is checked to parse as Python 3.10, but it has not been run on 3.10–3.13.
- Claude's own usage cannot be read by a plugin, so Claude is never skipped for low usage; its value setting still applies.
- On Windows, Codex's sandbox may block commands such as `python` or `git` inside a worker run. Mechanical checks and reviews then run in your Claude session.
- Small, low-effort models sometimes answer without using their tools. Reviews by a stronger model (medium tasks and up by default) catch this; for simple tasks, read the report.

## Uninstall

`/plugin uninstall task-router@task-router`. Your setup and reports stay in `~/.claude/task-router/`; delete that folder if you no longer want them.

## License

MIT
