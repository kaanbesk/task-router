"""Detect optional CLIs and their locally available models."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .quota import read_quotas


def find_agy() -> str | None:
    found = shutil.which('agy')
    if found:
        return found
    local = os.environ.get('LOCALAPPDATA')
    if local:
        fallback = Path(local) / 'agy' / 'bin' / 'agy.exe'
        if fallback.is_file():
            return str(fallback)
    return None


def find_codex() -> str | None:
    return shutil.which('codex')


def _query(command: list[str]) -> subprocess.CompletedProcess | None:
    try:
        with tempfile.TemporaryDirectory(prefix='task-router-detect-', ignore_cleanup_errors=True) as neutral:
            return subprocess.run(
                command, cwd=neutral, capture_output=True, timeout=60,
                encoding='utf-8', errors='replace',
                env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
            )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _cached_models() -> list[str] | None:
    try:
        data = json.loads((Path.home() / '.codex' / 'models_cache.json').read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeError):
        return None
    models = []
    seen = set()

    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ('slug', 'id') and isinstance(item, str) and item not in seen:
                    seen.add(item)
                    models.append(item)
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(data)
    return models


def installed_tools() -> dict[str, bool]:
    """Cheap check for the session-start hook: no subprocess, no usage reading."""
    return {'claude': True, 'agy': find_agy() is not None, 'codex': find_codex() is not None}


def detect() -> dict[str, dict]:
    result = {'claude': {
        'installed': True, 'path': None, 'version': None, 'signed_in': True,
        'models': ['haiku', 'sonnet', 'opus'], 'reset_info': False,
    }}
    paths = {'agy': find_agy(), 'codex': find_codex()}
    quotas = read_quotas(paths['agy'], datetime.now(timezone.utc))
    for tool, path in paths.items():
        info = {'installed': bool(path), 'path': path, 'version': None,
                'signed_in': None, 'models': None, 'reset_info': False}
        result[tool] = info
        if path is None:
            continue
        version = _query([path, '--version'])
        if version is not None and version.returncode == 0:
            info['version'] = (version.stdout or '').strip() or None
        if tool == 'agy':
            models = _query([path, 'models'])
            info['signed_in'] = models is not None and models.returncode == 0
            if info['signed_in']:
                info['models'] = [line.split('\t', 1)[0].strip()
                                  for line in (models.stdout or '').splitlines() if '\t' in line]
            info['reset_info'] = any(q.resets_at is not None for key, q in quotas.items()
                                     if key.startswith('agy:'))
        else:
            info['signed_in'] = (Path.home() / '.codex' / 'auth.json').exists()
            info['models'] = _cached_models()
            info['reset_info'] = quotas['codex'].resets_at is not None
    return result


def suggest_model(wanted: str, available: list[str]) -> str:
    if wanted in available or not available:
        return wanted

    def prefix_length(model):
        length = 0
        for left, right in zip(wanted, model):
            if left != right:
                break
            length += 1
        return length

    return max(available, key=prefix_length)
