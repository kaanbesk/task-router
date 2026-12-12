"""Configuration defaults and atomic local storage."""

import json
import os
from pathlib import Path
import tempfile

LEVELS = ('simple', 'medium', 'high', 'long')
KINDS = ('code', 'research', 'writing', 'visual', 'architecture')
STRENGTHS = KINDS + ('small',)
VALUES = ('plentiful', 'valuable')
REVIEW_POLICIES = ('always', 'medium_up', 'on_failure', 'never')


class ConfigError(Exception):
    """The configuration cannot be decoded."""


def home() -> Path:
    override = os.environ.get('TASK_ROUTER_HOME')
    return Path(override).expanduser() if override else Path.home() / '.claude' / 'task-router'


def default_config() -> dict:
    return {
        'version': 1,
        'tools': {
            'claude': {
                'enabled': True, 'installed': True, 'value': 'valuable',
                'strengths': ['code', 'architecture'],
                'models': {'simple': 'haiku', 'medium': 'sonnet', 'high': 'opus', 'long': 'sonnet'},
            },
            'agy': {
                'enabled': False, 'installed': False, 'value': 'plentiful',
                'strengths': ['research', 'writing', 'visual', 'small', 'architecture'],
                'models': {
                    'simple': ['gemini-4-hydrogen-low'],
                    'medium': ['claude-sonnet-5-5-medium', 'gemini-4-neon-medium'],
                    'high': ['claude-opus-5-5-high', 'gemini-4-carbon-high'],
                    'long': ['gemini-pro-orchestrator-neon'],
                },
                'visual_models': {
                    'simple': ['gemini-4-carbon-low'],
                    'medium': ['gemini-4-neon-medium'],
                    'high': ['gemini-4-carbon-high'],
                    'long': ['gemini-pro-orchestrator-neon'],
                },
            },
            'codex': {
                'enabled': False, 'installed': False, 'value': 'plentiful',
                'strengths': ['code', 'small', 'architecture'],
                'models': {
                    'simple': {'id': 'gpt-6-luna', 'effort': 'low'},
                    'medium': {'id': 'gpt-6.1-sol', 'effort': 'medium'},
                    'high': {'id': 'gpt-6-astra', 'effort': 'high'},
                    'long': {'id': 'gpt-6.1-sol', 'effort': 'medium'},
                },
            },
        },
        'floors': {'valuable': 30, 'plentiful': 10},
        'review': 'medium_up', 'reset_window_hours': 24,
        'reset_min_remaining': 50, 'timeout': 900,
    }


def load() -> dict | None:
    try:
        text = (home() / 'config.json').read_text(encoding='utf-8')
    except FileNotFoundError:
        return None
    except UnicodeError as exc:
        raise ConfigError('Invalid configuration JSON.') from exc
    try:
        return json.loads(text)
    except (ValueError, UnicodeError) as exc:
        raise ConfigError('Invalid configuration JSON.') from exc


def save(cfg: dict) -> Path:
    folder = home()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / 'config.json'
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder,
                                         prefix='.config-', suffix='.tmp', delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(cfg, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target


def agy_group(model_id: str) -> str:
    return 'gemini' if model_id.startswith('gemini') else 'claude-gpt'
