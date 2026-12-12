"""Read CLI usage limits without invoking a model or opening credentials."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from collections.abc import Iterable
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile


@dataclass(frozen=True)
class Quota:
    key: str
    remaining: float | None
    resets_at: datetime | None


def _iso_time(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def parse_agy_usage(text: str) -> dict[str, Quota]:
    groups = {'Gemini Models': 'agy:gemini', 'Claude and GPT models': 'agy:claude-gpt'}
    result = {key: Quota(key, None, None) for key in groups.values()}
    for line in text.splitlines():
        fields = line.split('\t')
        if len(fields) < 3:
            continue
        key = groups.get(fields[0].strip())
        match = re.fullmatch(r'(\d+(?:\.\d+)?)%', fields[2].strip())
        if key is None or match is None:
            continue
        remaining = float(match[1])
        if not 0 <= remaining <= 100:
            continue
        current = result[key]
        if current.remaining is None or remaining < current.remaining:
            result[key] = Quota(key, remaining, _iso_time(fields[3].strip()) if len(fields) > 3 else None)
    return result


def _newest_limits(lines: Iterable[str]) -> dict | None:
    newest = None
    newest_key = None
    for index, line in enumerate(lines):
        try:
            record = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(record, dict):
            continue
        payload = record.get('payload')
        if not isinstance(payload, dict) or not isinstance(payload.get('rate_limits'), dict):
            continue
        timestamp = _iso_time(record.get('timestamp'))
        key = (timestamp or datetime.min.replace(tzinfo=timezone.utc), index)
        if newest_key is None or key > newest_key:
            newest_key, newest = key, payload['rate_limits']
    return newest


def _codex_quota(limits: dict | None, now: datetime) -> Quota:
    windows = []
    if limits is not None:
        for name in ('primary', 'secondary'):
            window = limits.get(name)
            if not isinstance(window, dict):
                continue
            used = window.get('used_percent')
            if isinstance(used, bool) or not isinstance(used, (int, float)) or not 0 <= used <= 100:
                continue
            reset = window.get('resets_at')
            resets_at = None
            if isinstance(reset, (int, float)) and not isinstance(reset, bool):
                try:
                    if math.isfinite(reset):
                        resets_at = datetime.fromtimestamp(reset, timezone.utc)
                except (ValueError, OverflowError, OSError):
                    pass
            remaining = 100.0 if resets_at is not None and resets_at < now else 100.0 - used
            windows.append(Quota('codex', remaining, resets_at))
    return min(windows, key=lambda q: q.remaining) if windows else Quota('codex', None, None)


def parse_codex_events(lines: Iterable[str], now: datetime) -> Quota:
    return _codex_quota(_newest_limits(lines), now)


def read_codex_quota(now: datetime, days: int = 3) -> Quota:
    unknown = Quota('codex', None, None)
    cutoff = (now - timedelta(days=days)).timestamp()
    files = []
    try:
        for path in (Path.home() / '.codex' / 'sessions').rglob('*.jsonl'):
            try:
                modified = path.stat().st_mtime
                if modified >= cutoff:
                    files.append((modified, path))
            except OSError:
                continue
        files.sort(key=lambda item: item[0], reverse=True)
        for _, path in files:
            try:
                with path.open(encoding='utf-8', errors='replace') as handle:
                    limits = _newest_limits(handle)
                if limits is not None:
                    return _codex_quota(limits, now)
            except OSError:
                continue
    except OSError:
        pass
    return unknown


def read_quotas(agy_path: str | None, now: datetime) -> dict[str, Quota]:
    result = parse_agy_usage('')
    result['claude'] = Quota('claude', None, None)
    result['codex'] = read_codex_quota(now)
    if agy_path:
        try:
            with tempfile.TemporaryDirectory(prefix='task-router-quota-', ignore_cleanup_errors=True) as neutral:
                proc = subprocess.run(
                    [agy_path, 'usage'], cwd=neutral, capture_output=True, timeout=60,
                    encoding='utf-8', errors='replace',
                    env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
                )
            if proc.returncode == 0:
                result.update(parse_agy_usage(proc.stdout or ''))
        except (OSError, subprocess.TimeoutExpired):
            pass
    return result


def effective_remaining(q: Quota) -> float:
    return 50 if q.remaining is None else q.remaining
