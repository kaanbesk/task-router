---
name: route-setup
description: Set up task-router - detect Claude, Codex CLI and Antigravity CLI, then choose which to use, how valuable each one's usage is and what each is good at. Run it yourself with /task-router:route-setup; run it again any time to change your choices.
disable-model-invocation: true
---

# task-router setup

Walk the user through setup. Ask with the AskUserQuestion tool; keep every question short and in English unless the user writes in another language.

## 1. Show the requirements

Show this text as is:

> **Requirements**
> - **Claude Code** with plugin support (this plugin runs inside it).
> - **Python 3.10 or newer**, available as `py -3` (Windows) or `python3`. Standard library only; nothing is installed.
> - **Windows 10/11** for this version. Other systems are not supported yet.
> - **Optional — Antigravity CLI (`agy`)**: installed, on PATH and signed in, if you want tasks routed to it.
> - **Optional — Codex CLI (`codex`)**: installed, on PATH and signed in, if you want tasks routed to it.
> - **Optional — Git**, for listing changed files after a task.
>
> **What this plugin does not do**
> - It never asks for, reads or stores API keys or tokens. Usage limits are read only through each CLI's own commands and local usage records.
> - It never routes a task unless you run `/task-router:route`.
> - It never calls Claude by itself; when Claude is the best fit, it tells your current session to do the work.

## 2. Detect

Run `bash "${CLAUDE_PLUGIN_ROOT}/scripts/task-router" detect --json` and show a short table: tool, installed, signed in, version, whether reset times are available. If the command is not found or says Python is missing, show the error, point to the Requirements and stop.

If task-router already has a saved setup (`bash "${CLAUDE_PLUGIN_ROOT}/scripts/task-router" show-config` prints it), say so and use the saved answers as the defaults below.

## 3. Ask, per installed tool

Claude is always available (it is this session). For **each installed tool**, ask:

1. **Use it?** Yes / No. Tools that are not installed are not offered; tell the user how to install them only if they ask.
2. **How valuable is its usage to you?**
   - `plentiful` — use it freely for small and everyday work.
   - `valuable` — use it where it is the right tool; do not spend it on small tasks or on work another tool does better. It is not a last resort.
3. **What should it be used for?** (multiSelect) `code`, `research & reading`, `writing`, `visual`, `architecture & hard bugs`, `small tasks`.

Suggested defaults to preselect / recommend:

| Tool | Value | Strengths |
|---|---|---|
| Claude | valuable | code, architecture & hard bugs |
| Antigravity | plentiful | research & reading, writing, visual, small tasks, architecture & hard bugs |
| Codex | plentiful | code, small tasks, architecture & hard bugs |

Then ask once: **Review results with a stronger model?** `medium and above (Recommended)` / `always` / `only when checks fail` / `never`.

## 4. Save

Build this JSON (strength ids: `code`, `research`, `writing`, `visual`, `architecture`, `small`; review ids: `medium_up`, `always`, `on_failure`, `never`):

```json
{"tools": {"claude": {"enabled": true, "value": "valuable", "strengths": ["code", "architecture"]},
           "codex": {"enabled": true, "value": "plentiful", "strengths": ["code", "small", "architecture"]},
           "agy": {"enabled": false, "value": "plentiful", "strengths": []}},
 "review": "medium_up"}
```

Run:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/task-router" setup --answers - <<'EOF'
<the JSON>
EOF
```

Show the summary it prints. If it reports a model id that was replaced by a closer available one, mention it. Finish with: "You can try it with `/task-router:route --explain <task>`; nothing runs in explain mode."
