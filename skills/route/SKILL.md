---
name: route
description: Send a task to the best-fitting tool (Claude, Codex CLI or Antigravity CLI) using your saved task-router setup. Run it yourself with /task-router:route; add --explain to see the choice without running anything.
disable-model-invocation: true
argument-hint: "[--explain] <task description>"
---

# Route a task

The user asked you to route this task: `$ARGUMENTS`

Run the tool as `bash "${CLAUDE_PLUGIN_ROOT}/scripts/task-router"` (written out in full in the commands below). It never calls Claude itself; when Claude is the best fit it tells you to do the work.

## 1. Classify

Pick one **kind** and one **level** for the task and state them in one line before running anything:

- kind: `code` (write/fix/refactor/test code), `research` (read, search, compare, summarize sources), `writing` (docs, reports, copy), `visual` (images, UI look, diagrams), `architecture` (design decisions, hard bugs).
- level: `simple` (a few minutes, one obvious step), `medium` (normal multi-step work), `high` (hard, risky or design-heavy), `long` (large multi-hour batch).

If the user gave `--kind` or `--level` in the arguments, use theirs.

Decide whether the worker may edit files (`--write`). Default is read-only; use `--write` only when the task clearly asks for changes, and only in the project folder. If the project has an obvious test command for this change, pass it with `--test "<command>"`.

## 2. Explain mode

If the arguments start with `--explain`, run:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/task-router" route --explain --kind <kind> --level <level> --dir "<project folder>" --task -  <<'EOF'
<task text>
EOF
```

Show the output to the user as is and stop. Nothing is run and no usage is spent.

## 3. Run

Write the full task text (with the context a fresh worker needs: goal, files, constraints, what "done" means) and run:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/task-router" route --kind <kind> --level <level> --dir "<project folder>" [--write] [--test "<cmd>"] --task - <<'EOF'
<task text>
EOF
```

Exit codes:

- `0` — the worker finished. Read the summary lines (`worker=`, `checks:`, `review:`) and the report.
- `2` — the worker failed (reasons are in `tried:` / `checks:`). Tell the user and decide with them, or do it yourself in this session if that is clearly cheaper; say which and why in one line.
- `3` — no tool is available or setup is missing. If the message says to run setup, tell the user to run `/task-router:route-setup`. Otherwise explain the reasons it printed.
- `10` — a `DELEGATE tool=claude model=<model>` line: do the task with a subagent on that model (`haiku`, `sonnet` or `opus`), or yourself if that model is your current one.

## 4. Verify

Always check the result yourself briefly: do the changed files match the task, do the claims in the report hold?

If the summary says `review: yes reviewer=<tool:model>`, run:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/task-router" review --kind <kind> --level <level> --dir "<project folder>" --report "<report path>" --worker <worker tool>
```

Exit `10` means do the review with a subagent on the given model (read-only: it must not edit files). Report the review findings to the user, most severe first. Fixing them is your decision with the user; do not loop the worker automatically.

## 5. Report

Tell the user: which tool and model did the work and why (one line), what changed, check and review results, and anything left open.
