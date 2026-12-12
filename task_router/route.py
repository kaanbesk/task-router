"""Pure task selection: fit first, then value and quota availability."""

from dataclasses import dataclass
from datetime import datetime

from .config import agy_group
from .quota import Quota, effective_remaining


@dataclass(frozen=True)
class Task:
    kind: str
    level: str


@dataclass
class Candidate:
    tool: str
    model: str | None
    effort: str | None
    quota_key: str
    fit: int
    value: str
    effective_value: str
    eligible: bool
    reason: str


@dataclass
class Decision:
    task: Task
    worker: Candidate | None
    candidates: list[Candidate]
    review: str
    reviewer: Candidate | None


def next_level(level: str) -> str:
    return {'simple': 'medium', 'medium': 'high', 'high': 'high', 'long': 'high'}[level]


def _quota(key: str, quotas: dict[str, Quota]) -> Quota:
    return quotas.get(key, Quota(key, None, None))


def _candidates(task: Task, cfg: dict, quotas: dict[str, Quota], now: datetime,
                exclude_tool: str | None) -> list[Candidate]:
    candidates = []
    considered = []
    for tool in ('agy', 'codex', 'claude'):
        settings = cfg['tools'][tool]
        value = settings['value']
        candidate = Candidate(tool, None, None, tool, 0, value, value, False, '')
        candidates.append(candidate)
        if not settings['enabled']:
            candidate.reason = 'disabled'
            continue
        if tool != 'claude' and not settings['installed']:
            candidate.reason = 'not installed'
            continue
        candidate.eligible = True
        considered.append(candidate)
        floor = cfg['floors'][value]
        if tool == 'agy':
            models = settings['visual_models' if task.kind == 'visual' else 'models'][task.level]
            candidate.model = next(
                (model for model in models
                 if effective_remaining(_quota('agy:' + agy_group(model), quotas)) >= floor),
                models[0],
            )
            candidate.quota_key = 'agy:' + agy_group(candidate.model)
        elif tool == 'codex':
            model = settings['models'][task.level]
            candidate.model, candidate.effort = model['id'], model['effort']
        else:
            candidate.model = settings['models'][task.level]
        candidate.fit = (2 if task.kind in settings['strengths'] else 0)
        candidate.fit += int(task.level == 'simple' and 'small' in settings['strengths'])

    def below_floor(candidate: Candidate) -> bool:
        if candidate.tool == 'claude':
            return False
        remaining = effective_remaining(_quota(candidate.quota_key, quotas))
        return remaining < cfg['floors'][candidate.value]

    # Work never waits: if every tool that lists this strength is below its floor,
    # the remaining tools take it as a fallback.
    listed = any(c.fit > 0 for c in considered)
    available_strength = any(c.fit > 0 and not below_floor(c) for c in considered)
    for candidate in considered:
        if candidate.fit == 0 and available_strength:
            candidate.eligible, candidate.reason = False, 'not a strength'
        elif candidate.fit == 0:
            candidate.reason = ('no available tool lists this strength' if listed
                                else 'no tool lists this strength')
        else:
            candidate.reason = f'strength fit {candidate.fit}'

        quota = _quota(candidate.quota_key, quotas)
        remaining = effective_remaining(quota)
        floor = cfg['floors'][candidate.value]
        if candidate.eligible and below_floor(candidate):
            candidate.eligible = False
            candidate.reason = f'below floor {remaining:g}% < {floor:g}%'

        reset_note = ''
        if candidate.value == 'valuable' and quota.resets_at is not None:
            hours = (quota.resets_at - now).total_seconds() / 3600
            if 0 <= hours <= cfg['reset_window_hours'] and remaining >= cfg['reset_min_remaining']:
                candidate.effective_value = 'plentiful'
                reset_note = f'; resets in {hours:g}h, used freely'
        if candidate.eligible:
            usage = 'unknown (treated as 50%)' if quota.remaining is None else f'{remaining:g}% remaining'
            candidate.reason += f'; {candidate.effective_value}; {usage}{reset_note}'

    plentiful_option = any(c.eligible and c.effective_value == 'plentiful' and c.fit > 0
                           for c in candidates)
    if task.level == 'simple' and plentiful_option:
        for candidate in candidates:
            if candidate.eligible and candidate.effective_value == 'valuable':
                candidate.eligible = False
                candidate.reason = 'valuable; simple task and a plentiful option exists'

    if exclude_tool is not None and any(c.eligible and c.tool != exclude_tool for c in candidates):
        for candidate in candidates:
            if candidate.tool == exclude_tool and candidate.eligible:
                candidate.eligible, candidate.reason = False, 'same tool as worker'

    tool_order = {'agy': 0, 'codex': 1, 'claude': 2}
    return sorted(candidates, key=lambda c: (
        not c.eligible, -c.fit if c.eligible else 0,
        0 if c.effective_value == 'plentiful' else 1,
        tool_order[c.tool],
    ))


def decide(task: Task, cfg: dict, quotas: dict[str, Quota], now: datetime,
           exclude_tool: str | None = None) -> Decision:
    candidates = _candidates(task, cfg, quotas, now, exclude_tool)
    worker = next((candidate for candidate in candidates if candidate.eligible), None)
    policy = cfg['review']
    if policy == 'always' or policy == 'medium_up' and task.level != 'simple':
        review = 'yes'
    elif policy == 'never':
        review = 'no'
    else:
        review = 'if_checks_fail'
    reviewer = None
    if review != 'no' and worker is not None:
        # Select a reviewer once. Reviewers do not recursively need reviewers.
        options = _candidates(Task(task.kind, next_level(task.level)), cfg, quotas, now, worker.tool)
        reviewer = next((candidate for candidate in options if candidate.eligible), None)
    return Decision(task, worker, candidates, review, reviewer)


def explain(decision: Decision) -> str:
    lines = [f'{"✓" if c.eligible else "✗"} {c.tool} {c.model or "-"} — {c.reason}'
             for c in decision.candidates]
    if decision.worker is None:
        lines.append('No tool is available for this task.')
    reviewer = decision.reviewer
    suffix = f' reviewer={reviewer.tool}:{reviewer.model}' if reviewer is not None else ''
    lines.append(f'Review: {decision.review}{suffix}')
    return '\n'.join(lines)
