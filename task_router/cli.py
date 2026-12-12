"""Command-line interface for setup, routing and session checks."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from . import config
from .detect import detect, installed_tools, suggest_model
from .quota import read_quotas
from .route import Task, decide, explain, next_level
from .runner import run, mechanical_checks


def _read(source):
    if source == '-':
        if hasattr(sys.stdin, 'buffer'):
            return sys.stdin.buffer.read().decode('utf-8-sig')
        return sys.stdin.read().lstrip('\ufeff')
    return Path(source).read_text(encoding='utf-8-sig')


def _positive(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError('must be positive')
    return number


def build_parser():
    parser = argparse.ArgumentParser(description='Route tasks by fit, value and available usage.')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('detect', 'quota'):
        commands.add_parser(name).add_argument('--json', action='store_true')
    commands.add_parser('show-config')
    commands.add_parser('check')
    commands.add_parser('setup').add_argument('--answers', required=True)
    for name in ('route', 'review'):
        command = commands.add_parser(name)
        command.add_argument('--kind', choices=config.KINDS, required=True)
        command.add_argument('--level', choices=config.LEVELS, required=True)
        command.add_argument('--dir', required=True)
        if name == 'route':
            command.add_argument('--task', required=True)
            command.add_argument('--write', action='store_true')
            command.add_argument('--test')
            command.add_argument('--timeout', type=_positive)
            command.add_argument('--explain', action='store_true')
        else:
            command.add_argument('--report', required=True)
            command.add_argument('--worker', choices=('claude', 'agy', 'codex'), required=True)
    return parser


def _json(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _quota_text(quotas):
    return 'quota: ' + ' '.join(
        f'{key}=' + ('unknown' if q.remaining is None else f'{q.remaining:g}%')
        + (f' resets={q.resets_at.isoformat()}' if q.resets_at else '')
        for key, q in quotas.items())


def _setup(answers):
    if not isinstance(answers, dict) or set(answers) - {'tools', 'review'}:
        raise ValueError('Answers must contain tools and/or review.')
    cfg = config.load() or config.default_config()
    tools = answers.get('tools', {})
    if not isinstance(tools, dict) or set(tools) - set(cfg['tools']):
        raise ValueError('Unknown tool in answers.')
    review = answers.get('review', cfg['review'])
    if review not in config.REVIEW_POLICIES:
        raise ValueError('Invalid review policy.')
    info = detect()
    replacements = []
    for name, settings in cfg['tools'].items():
        supplied = tools.get(name, {})
        if not isinstance(supplied, dict) or set(supplied) - {'enabled', 'value', 'strengths'}:
            raise ValueError(f'Invalid settings for {name}.')
        if 'enabled' in supplied and not isinstance(supplied['enabled'], bool):
            raise ValueError(f'{name}: enabled must be a boolean.')
        if 'value' in supplied and supplied['value'] not in config.VALUES:
            raise ValueError(f'{name}: invalid value.')
        if 'strengths' in supplied and (not isinstance(supplied['strengths'], list)
                                        or any(s not in config.STRENGTHS for s in supplied['strengths'])):
            raise ValueError(f'{name}: invalid strengths.')
        settings.update(supplied)
        settings['installed'] = info[name]['installed']
        if settings['enabled'] and not settings['installed']:
            raise ValueError(f'{name} is not installed; it cannot be enabled.')
        if name == 'agy' and info[name].get('models'):
            available = info[name]['models']
            for field in ('models', 'visual_models'):
                for level, models in settings[field].items():
                    mapped = []
                    for model in models:
                        replacement = suggest_model(model, available)
                        if replacement != model:
                            replacements.append(f'Model replaced: {model} -> {replacement}')
                        if replacement not in mapped:
                            mapped.append(replacement)
                    settings[field][level] = mapped
    cfg['review'] = review
    path = config.save(cfg)
    print(f'Setup saved: {path}')
    for line in dict.fromkeys(replacements):
        print(line)
    for name, settings in cfg['tools'].items():
        print(f'{name}: enabled={str(settings["enabled"]).lower()} value={settings["value"]} '
              f'strengths={",".join(settings["strengths"])}')
    print(f'Review policy: {review}')
    return 0


def _check():
    try:
        cfg = config.load()
        if cfg is None:
            print(json.dumps({'systemMessage': 'task-router is not set up yet. Run /task-router:route-setup to configure it.'}))
            return 0
        found = installed_tools()
        messages = []
        labels = {'codex': 'Codex CLI', 'agy': 'Antigravity CLI', 'claude': 'Claude'}
        for name, settings in cfg['tools'].items():
            installed = found[name]
            if installed != settings['installed']:
                settings['installed'] = installed
                message = (f'{labels[name]} is now available; run /task-router:route-setup to enable it.'
                           if installed else f'{labels[name]} is no longer found; it will be skipped.')
                messages.append(message)
        if messages:
            config.save(cfg)
            # A hook must print a single JSON object.
            print(json.dumps({'systemMessage': ' '.join(messages)}))
    except Exception:
        # SessionStart must never stop the caller, even if local state is broken.
        pass
    return 0


def _delegate(candidate, kind, level):
    print(f'DELEGATE tool=claude model={candidate.model} kind={kind} level={level}')
    return 10


def _execute(args):
    cfg = config.load()
    if cfg is None:
        print('task-router is not set up. Run /task-router:route-setup first.')
        return 3
    workdir = Path(args.dir).expanduser().resolve()
    if not workdir.is_dir():
        raise ValueError('--dir must be an existing directory.')
    task = _read(args.task) if args.command == 'route' else None
    if task is not None and not task.strip():
        raise ValueError('Task must not be empty.')
    info = detect()
    for name, settings in cfg['tools'].items():
        settings['installed'] = info[name]['installed']
    now = datetime.now(timezone.utc)
    quotas = read_quotas(info['agy']['path'], now)
    if args.command == 'review':
        report = Path(args.report).read_text(encoding='utf-8-sig')
        task = ('Review the following worker report against the actual files in the working directory. '
                'Check its claims and verification evidence. Do not edit files. '
                'List problems by severity and identify any unverified claims.\n\nWorker report:\n' + report)
        decision = decide(Task(args.kind, next_level(args.level)), cfg, quotas, now,
                          exclude_tool=args.worker)
    else:
        decision = decide(Task(args.kind, args.level), cfg, quotas, now)
        if args.explain:
            print(explain(decision))
            print(_quota_text(quotas))
            return 0
    if decision.worker is None:
        print(explain(decision))
        print(_quota_text(quotas))
        return 3
    options = [c for c in decision.candidates if c.eligible][:2]
    attempts = []
    for candidate in options:
        if candidate.tool == 'claude':
            if attempts:
                print('tried: ' + '; '.join(attempts))
            return _delegate(candidate, args.kind, decision.task.level)
        result = run(candidate, task, workdir, getattr(args, 'write', False),
                     getattr(args, 'timeout', None) or cfg['timeout'],
                     info['agy']['path'], info['codex']['path'])
        attempts.append(f'{candidate.tool}: {result.reason or "ok"}')
        if not result.reason and result.exit_code == 0 and result.report.strip():
            break
    problems = mechanical_checks(result, workdir, getattr(args, 'test', None))
    review = decision.review == 'yes' or decision.review == 'if_checks_fail' and bool(problems)
    # A fallback may change which tool must be excluded from review.
    reviewer = decide(Task(args.kind, next_level(decision.task.level)), cfg, quotas, now,
                      exclude_tool=result.tool).worker if review else None
    print(f'worker={result.tool} model={result.model} exit={result.exit_code} '
          f'report={result.report_path} log={result.log_path}')
    print('changed: ' + result.changed)
    print('tried: ' + '; '.join(attempts))
    print('checks: ' + ('; '.join(problems) if problems else 'ok'))
    print(f'review: {"yes" if review else "no"} reviewer='
          + (f'{reviewer.tool}:{reviewer.model}' if reviewer else 'none'))
    print(result.report)
    return 2 if problems else 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    args = build_parser().parse_args(argv)
    if args.command == 'check':
        return _check()
    try:
        if args.command == 'detect':
            info = detect()
            if args.json:
                _json(info)
            else:
                print('tool\tinstalled\tsigned_in\tversion\treset_info')
                for name, item in info.items():
                    print(f'{name}\t{item["installed"]}\t{item["signed_in"]}\t'
                          f'{item["version"] or "unknown"}\t{item["reset_info"]}')
            return 0
        if args.command == 'quota':
            from .detect import find_agy
            quotas = read_quotas(find_agy(), datetime.now(timezone.utc))
            if args.json:
                _json({key: {'remaining': q.remaining,
                             'resets_at': q.resets_at.isoformat() if q.resets_at else None}
                       for key, q in quotas.items()})
            else:
                print(_quota_text(quotas))
            return 0
        if args.command == 'show-config':
            cfg = config.load()
            if cfg is None:
                print('No setup saved yet.')
            else:
                _json(cfg)
            return 0
        if args.command == 'setup':
            return _setup(json.loads(_read(args.answers)))
        return _execute(args)
    except (OSError, ValueError, UnicodeError, config.ConfigError) as exc:
        print(f'task-router: {exc}', file=sys.stderr)
        return 2
