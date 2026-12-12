"""Run optional workers and collect reports and mechanical evidence."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from .config import home
from .route import Candidate

ERROR_MARKERS = ('quota', 'rate limit', '429', 'exhausted', 'unauthorized')


@dataclass
class RunResult:
    tool: str
    model: str
    exit_code: int
    reason: str
    report: str
    report_path: Path
    log_path: Path
    changed: str
    elapsed: float


def _options():
    return {'encoding': 'utf-8', 'errors': 'replace',
            'env': {**os.environ, 'PYTHONIOENCODING': 'utf-8'}}


def task_header(workdir: Path, write: bool) -> str:
    permission = ('You may read files in this directory and edit files only inside it'
                  if write else
                  'You may read any file in this directory and run read-only commands '
                  '(listing, searching, viewing). Do not create, edit or delete files')
    return (f'Working directory: {workdir}\n{permission}.\n'
            'Do the task with the files; read-only does not mean you should not read them.\n'
            'Finish with a full report: what you did, files changed, '
            'verification run and result, open risks.\n\n')


def build_command(c: Candidate, workdir: Path, write: bool, timeout: int,
                  report_path: Path, git_repo: bool, task: str,
                  agy_path: str | None, codex_path: str | None) -> list[str]:
    if c.tool == 'agy':
        if not agy_path:
            raise FileNotFoundError('Antigravity CLI is not installed.')
        command = [agy_path, '--model', c.model, '--print', task_header(workdir, write) + task,
                   '--print-timeout', f'{timeout}s', '--output-format', 'text', '--add-dir', str(workdir)]
        if write:
            command.extend(['--mode', 'accept-edits'])
        return command
    if c.tool != 'codex':
        raise ValueError('Claude must be delegated by the calling session.')
    if not codex_path:
        raise FileNotFoundError('Codex CLI is not installed.')
    command = [codex_path, 'exec', '-m', c.model, '-c', f'model_reasoning_effort="{c.effort}"',
               '--sandbox', 'workspace-write' if write else 'read-only', '-C', str(workdir),
               '-o', str(report_path)]
    if not git_repo:
        command.append('--skip-git-repo-check')
    return command + ['-']


def is_git_repo(directory):
    try:
        proc = subprocess.run(['git', '-C', str(directory), 'rev-parse', '--is-inside-work-tree'],
                              capture_output=True, timeout=15, **_options())
        if proc.returncode == 0 and (proc.stdout or '').strip() == 'true':
            return True
    except (OSError, subprocess.TimeoutExpired):
        pass
    return any((parent / '.git').exists() for parent in (directory, *directory.parents))


def snapshot_files(directory):
    found = {}
    for root, dirs, files in os.walk(directory):
        dirs[:] = [name for name in dirs if name != '.git']
        for name in files:
            path = Path(root) / name
            try:
                stat = path.stat()
                found[path] = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                continue
    return found


def changed_files(directory, git_repo, before, excluded):
    if git_repo:
        try:
            proc = subprocess.run(['git', '-C', str(directory), 'diff', '--stat', 'HEAD'],
                                  capture_output=True, timeout=15, **_options())
            return ((proc.stdout or '').strip() or 'none (git diff --stat)'
                    if proc.returncode == 0 else 'git diff --stat unavailable')
        except (OSError, subprocess.TimeoutExpired):
            return 'git diff --stat unavailable'
    after = snapshot_files(directory)
    names = [str(path.relative_to(directory)) for path, stat in after.items()
             if path not in excluded and before.get(path) != stat]
    names.extend(str(path.relative_to(directory)) + ' (deleted)' for path in before
                 if path not in after and path not in excluded)
    return ', '.join(sorted(names)) or 'none'


def append_log(record: dict) -> None:
    folder = home()
    folder.mkdir(parents=True, exist_ok=True)
    # Only structured metadata is recorded; callers must not supply task text.
    with (folder / 'log.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + '\n')


def _error_marker(stderr):
    text = stderr.casefold()
    return next((marker for marker in ERROR_MARKERS if marker in text), None)


def run(c: Candidate, task: str, workdir: Path, write: bool, timeout: int,
        agy_path, codex_path) -> RunResult:
    started = time.monotonic()
    workdir = workdir.resolve()
    git_repo = is_git_repo(workdir)
    before = {} if git_repo else snapshot_files(workdir)
    folder = home() / 'runs'
    folder.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents collisions between simultaneous runs.
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    with tempfile.NamedTemporaryFile(prefix=f'{stamp}-{c.tool}-', suffix='.md',
                                     dir=folder, delete=False) as handle:
        report_path = Path(handle.name)
    log_path = Path(str(report_path) + '.log')
    reason, code = '', 2
    with tempfile.TemporaryFile(mode='w+', encoding='utf-8', errors='replace') as stdout, \
            tempfile.TemporaryFile(mode='w+', encoding='utf-8', errors='replace') as stderr:
        try:
            command = build_command(c, workdir, write, timeout, report_path, git_repo,
                                    task, agy_path, codex_path)
            options = dict(cwd=str(workdir), stdout=stdout, stderr=stderr, timeout=timeout, **_options())
            if c.tool == 'codex':
                options['input'] = task_header(workdir, write) + task
            else:
                options['stdin'] = subprocess.DEVNULL
            code = subprocess.run(command, **options).returncode
            if code:
                reason = f'exit code {code}'
        except subprocess.TimeoutExpired:
            reason, code = 'timeout', 124
        except OSError as exc:
            reason = f'could not start worker: {exc}'
        stdout.seek(0)
        stderr.seek(0)
        out, err = stdout.read(), stderr.read()
    log_path.write_text(f'[stdout]\n{out}\n[stderr]\n{err}', encoding='utf-8')
    if c.tool == 'agy':
        report_path.write_text(out, encoding='utf-8')
    report = report_path.read_text(encoding='utf-8', errors='replace')
    if code != 0 or not report.strip():
        marker = _error_marker(err)
        if marker:
            reason = '; '.join(filter(None, [reason, f'error marker: {marker}']))
    if not report.strip():
        reason = '; '.join(filter(None, [reason, 'empty report']))
    changed = changed_files(workdir, git_repo, before, {report_path, log_path})
    result = RunResult(c.tool, c.model, code, reason, report, report_path, log_path,
                       changed, time.monotonic() - started)
    append_log({'time': datetime.now(timezone.utc).isoformat(), 'tool': c.tool,
                'model': c.model, 'exit_code': code, 'elapsed': round(result.elapsed, 3)})
    return result


def mechanical_checks(r: RunResult, workdir: Path, test_cmd: str | None) -> list[str]:
    problems = []
    if r.exit_code:
        problems.append(f'exit code {r.exit_code}')
    if not r.report.strip():
        problems.append('empty report')
    if r.exit_code != 0 or not r.report.strip():
        try:
            log = r.log_path.read_text(encoding='utf-8', errors='replace')
            stderr = log.partition('\n[stderr]\n')[2]
        except OSError:
            stderr = ''
        marker = _error_marker(stderr)
        if marker:
            problems.append(f'error marker: {marker}')
    if r.reason and not problems:
        problems.append(r.reason)
    if test_cmd:
        try:
            proc = subprocess.run(test_cmd, shell=True, cwd=workdir, timeout=600,
                                  capture_output=True, **_options())
            if proc.returncode:
                problems.append(f'tests failed (exit {proc.returncode})')
        except subprocess.TimeoutExpired:
            problems.append('tests failed (exit 124)')
        except OSError:
            problems.append('tests failed (exit 2)')
    return problems
