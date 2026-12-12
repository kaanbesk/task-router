<p align="center">
  <img src=".claude-plugin/icon.png" alt="task-router icon" width="120">
</p>

<h1 align="center">task-router</h1>

<p align="center">
  Send each task to the tool that fits it best: <b>Claude</b>, <b>Codex CLI</b> or <b>Antigravity CLI</b>.<br>
  Fit first, then value. No wasted usage, and no hoarding either.
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue.svg">
  <img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude%20Code-plugin-d97757.svg">
  <a href="https://github.com/kaanbesk/task-router/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/kaanbesk/task-router/actions/workflows/tests.yml/badge.svg"></a>
</p>

---

If you pay for more than one AI coding tool, you have probably done this by hand: small chores to the tool with plenty of usage left, hard design work to the strongest model, images to the one that draws well, and a nervous look at the usage meter before each choice. **task-router** does that routing for you, from Claude Code, using rules you set once.

## How it decides

You tell it, once, for each installed tool:

- **whether to use it**,
- **how valuable its usage is to you**: `plentiful` (use freely) or `valuable` (use where it is the right tool),
- **what it is good at**: code, research and reading, writing, visual work, architecture and hard bugs, small tasks.

Then every task is routed by one rule: **fit first, then value.**

| Situation | What happens |
|---|---|
| A valuable tool is the best fit (for example Claude for code) | It gets the task. Valuable is not a last resort. |
| A simple task, and a plentiful tool can do it | The plentiful tool gets it; valuable usage is not spent on chores. |
| Two tools fit equally | The plentiful one goes first. |
| A tool is below its usage floor | It is skipped and the next fitting tool takes over. Work never waits. |
| Nothing lists this kind of work, or every fitting tool is out | The remaining tools take it as a fallback, and the explanation says so. |
| A valuable tool's window resets within 24 h with ≥50% unused | It is used freely until the reset. Saving usage that is about to expire is not saving. |
| A tool does not fit the task | It is never chosen just because it has usage left. |

After the work, results are checked mechanically (exit code, empty report, error markers, your test command) and, for medium and harder tasks, **reviewed by a stronger model**: one level up, from a different tool when possible, read-only.

## Quick start

In Claude Code:

```
/plugin marketplace add kaanbesk/task-router
/plugin install task-router@task-router
```

Start a new session, then run the setup once:

```
/task-router:route-setup
```

Setup lists the requirements, detects which tools are installed and signed in, asks the questions above, and saves your answers. Run it again any time to change them.

Try a task without running anything:

```
/task-router:route --explain fix the failing date parser test
```

```
✓ codex gpt-6-luna — strength fit 3; plentiful; 88% remaining
✗ agy gemini-4-hydrogen-low — below floor 1% < 10%
✗ claude haiku — valuable; simple task and a plentiful option exists
Review: if_checks_fail reviewer=claude:sonnet
```

Every option is listed with the reason it was picked or ruled out. Explain mode spends no usage.

Then run it for real:

```
/task-router:route fix the failing date parser test
```

Claude picks the kind and level of the task, task-router chooses the worker and runs it (read-only unless the task needs edits), checks the result, asks for a review when needed, and Claude reports back. When Claude itself is the best fit, task-router says so and your current session (or a subagent on the chosen model) does the work. Fixes stay your decision; the worker is never looped automatically.

## Kinds and levels

| Kind | For |
|---|---|
| `code` | writing, fixing, refactoring and testing code |
| `research` | reading, searching, comparing, summarizing |
| `writing` | docs, reports, copy |
| `visual` | images, UI look, diagrams |
| `architecture` | design decisions and hard bugs |

Levels: `simple`, `medium`, `high`, `long`. A reviewer works one level above the worker (`simple → medium`, `medium → high`).

Review policy (chosen in setup): `medium_up` (default: medium and harder tasks, plus simple tasks whose checks failed), `always`, `on_failure`, `never`.

## Where it works

task-router runs commands on your computer (Python and the Codex / Antigravity CLIs), so it works in **Claude Code**. In claude.ai chat, where Claude has no local shell, the skills appear but cannot run.

## Requirements

- **Claude Code** with plugin support (this plugin runs inside it).
- **Python 3.10 or newer**, available as `py -3` (Windows) or `python3`. Standard library only; nothing is installed.
- **Windows 10/11** for this version. Other systems are not supported yet.
- **Optional — Antigravity CLI (`agy`)**: installed, on PATH and signed in, if you want tasks routed to it.
- **Optional — Codex CLI (`codex`)**: installed, on PATH and signed in, if you want tasks routed to it.
- **Optional — Git**, for listing changed files after a task.

## Privacy and data

Everything below happens on your computer. task-router itself makes no network requests.

**What it runs**

- `scripts/task-router`, a small bash launcher that starts the bundled Python package `task_router` (readable source in this repository; standard library only).
- `agy --version`, `agy models`, `agy usage`, `codex --version` to detect tools and read usage.
- For a task: `agy --print ...` or `codex exec ...` with your task text, in the project folder you name. It never passes `--dangerously-skip-permissions` (agy) or `--dangerously-bypass-approvals-and-sandbox` (codex). Workers are read-only unless the task needs edits; then Codex runs with `--sandbox workspace-write` and Antigravity with `--mode accept-edits`, limited to that folder.
- Your test command, if you give one, in the project folder.
- At session start, a hook runs `task-router check`, which only looks for installed tools (no usage reading, no model calls).

**What it sends**

- The task text you route, and the files the worker reads, go to the tool you routed it to. **Codex CLI sends them to OpenAI and Antigravity CLI to Google**, under your own accounts and those services' terms. Tasks routed to Claude stay in your Claude session.

**What it reads**

- `agy usage` output and Codex's local usage records (`~/.codex/sessions/**/*.jsonl`, only the `rate_limits` entries) to know remaining usage and reset times.
- `~/.codex/models_cache.json` for available Codex model ids.
- Whether `~/.codex/auth.json` exists, to tell if Codex is signed in. The file is never opened.

**What it stores**

- Your setup choices: `~/.claude/task-router/config.json`.
- Worker reports and logs: `~/.claude/task-router/runs/`.
- A run log: `~/.claude/task-router/log.jsonl` (time, tool, model, exit code, duration; never the task text).

It never asks for, reads or stores API keys or tokens, and it never changes Claude's permission settings.

## Configuration

`~/.claude/task-router/config.json` is plain JSON. Setup writes it; you can also edit it:

| Key | Default | Meaning |
|---|---|---|
| `floors.valuable` / `floors.plentiful` | `30` / `10` | Below this % of remaining usage a tool is skipped. |
| `reset_window_hours` | `24` | How close a reset must be to use a valuable tool freely. |
| `reset_min_remaining` | `50` | …and how much usage must still be unused. |
| `timeout` | `900` | Seconds per worker run. |
| `tools.<tool>.models` | see file | Model per level. Setup replaces ids your CLI does not offer with the closest available one. |

## Command line

The skills run `scripts/task-router` from the plugin folder. From a clone of this repository you can run it yourself:

```
bash scripts/task-router detect          # what is installed and signed in
bash scripts/task-router quota           # current usage per tool
bash scripts/task-router show-config     # your saved setup
bash scripts/task-router route --explain --kind code --level simple --dir . --task task.txt
```

Without bash: `python -m task_router <command>` from the repository root.

Exit codes for `route` and `review`: `0` done, `2` worker failed, `3` nothing available or setup missing, `10` Claude should do it (a `DELEGATE` line names the model).

## Known limitations

- Windows only for now; tested on Windows 11. CI runs the tests on Python 3.10 and 3.14.
- A plugin cannot read Claude's own usage, so Claude is never skipped for low usage; its value setting still applies.
- On Windows, Codex's sandbox may block commands such as `python` or `git` inside a worker run. Mechanical checks and reviews then run in your Claude session.
- Small, low-effort models sometimes answer without using their tools. Reviews by a stronger model catch this for medium tasks and up; for simple tasks, read the report.

## Development

```
py -3 -m unittest discover -s tests -v
claude plugin validate .
claude --plugin-dir .
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Uninstall

`/plugin uninstall task-router@task-router`. Your setup and reports stay in `~/.claude/task-router/`; delete that folder if you no longer want them.

## License

[MIT](LICENSE)
