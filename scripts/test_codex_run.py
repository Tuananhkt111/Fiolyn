"""Exercises scripts/codex-run.sh case by case, in a scratch git repo, with a fake `codex` on PATH.

Usage: python -I -X utf8 scripts/test_codex_run.py
Exit code 0 when every case passes. No real Codex is started.
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix='fiolyn-codex-run-'))
D = TMP / 'repo'
BIN = TMP / 'bin'
LOG = TMP / 'log'
HOME = TMP / 'codex-home'
for var in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_PREFIX', 'CODEX', 'CODEX_HOME'):
  os.environ.pop(var, None)
results = []

# Records its arguments and stdin, prints two events and a warning, writes the -o file unless told not to, and
# exits with $FAKE_EXIT.
FAKE = '''#!/usr/bin/env bash
printf '%s\\n' "$@" > "$FAKE_LOG/args"
cat > "$FAKE_LOG/stdin"
out="" ; prev=""
for a in "$@" ; do [ "$prev" = "-o" ] && out="$a" ; prev="$a" ; done
printf '{"type":"thread.started"}\\n{"type":"turn.completed"}\\n'
printf 'fake warning\\n' >&2
[ -n "$out" ] && [ -z "${FAKE_NO_REPORT:-}" ] && printf 'fake final message\\n' > "$out"
exit "${FAKE_EXIT:-0}"
'''


def find_bash():
  """Git's bash on Windows (System32\\bash.exe is WSL)."""
  if os.name == 'nt':
    git = shutil.which('git')
    if git:
      for up in (Path(git).parent.parent, Path(git).parent.parent.parent):
        if (up / 'bin' / 'bash.exe').is_file():
          return str(up / 'bin' / 'bash.exe')
  return shutil.which('bash')


BASH = find_bash()


def git(*args):
  r = subprocess.run(['git', '-C', str(D), *args], capture_output=True, text=True, encoding='utf-8', errors='replace')
  if r.returncode:
    raise RuntimeError(f'git {" ".join(args)} failed ({r.returncode}): {r.stdout}{r.stderr}')
  return r.stdout


def runs():
  """The run folders, oldest first."""
  base = D / '.codex-runs'
  return sorted(p for p in base.iterdir()) if base.is_dir() else []


def reset():
  shutil.rmtree(D / '.codex-runs', ignore_errors=True)
  shutil.rmtree(LOG, ignore_errors=True)
  LOG.mkdir()
  shutil.rmtree(HOME, ignore_errors=True)
  HOME.mkdir()


def run(*args, cwd=None, **env):
  e = dict(os.environ)
  e['PATH'] = str(BIN) + os.pathsep + e['PATH']
  e['FAKE_LOG'] = LOG.as_posix()
  e['CODEX_HOME'] = HOME.as_posix()  # never the owner's own config
  e.update(env)
  r = subprocess.run([BASH, str(D / 'scripts' / 'codex-run.sh'), *args], cwd=cwd or D, env=e, capture_output=True,
                     text=True, encoding='utf-8', errors='replace', timeout=60)
  return r.returncode, r.stdout + r.stderr


def case(name, check):
  """`check()` returns '' when the case holds, else what went wrong."""
  reset()
  try:
    problem = check()
  except Exception as ex:  # a failed lookup is a failed case, not a crash of the suite
    problem = f'{type(ex).__name__}: {ex}'
  results.append(not problem)
  print(f'{"OK  " if not problem else "FAIL"} {name}' + ('' if not problem else f'\n     {problem[:600]}'))


def expect_refused(*args, code=2, **env):
  def check():
    got, out = run(*args, **env)
    if got != code:
      return f'exit {got}, expected {code}: {out}'
    if runs():
      return f'a run folder was written: {runs()}'
    if (LOG / 'args').exists():
      return 'codex was started'
    return ''
  return check


def run_txt(folder):
  return dict(line.split(': ', 1) for line in (folder / 'run.txt').read_text(encoding='utf-8').splitlines()
              if ': ' in line)


def check_dry_run():
  code, out = run('--brief', 'brief.md', '--effort', 'high', '--label', 'step1', '--dry-run')
  if code != 0:
    return f'exit {code}: {out}'
  for want in ('exec', '-s workspace-write', 'model_reasoning_effort', 'high', '--json', '.codex-runs/', '-step1'):
    if want not in out:
      return f'"{want}" missing from: {out}'
  if runs() or (LOG / 'args').exists():
    return 'a dry run wrote a run folder or started codex'
  return ''


def check_full_run():
  code, out = run('--brief', 'brief.md', '--effort', 'high', '--label', 'step1')
  if code != 0:
    return f'exit {code}: {out}'
  folders = runs()
  if len(folders) != 1 or not folders[0].name.endswith('-step1'):
    return f'run folders: {folders}'
  f = folders[0]
  brief = (D / 'brief.md').read_bytes()
  if (f / 'brief.md').read_bytes() != brief:
    return 'brief.md is not the brief'
  if (LOG / 'stdin').read_bytes() != brief:
    return 'codex did not get the brief on stdin'
  args = (LOG / 'args').read_text(encoding='utf-8').splitlines()
  for want in ('exec', 'workspace-write', 'model_reasoning_effort="high"', '--json', '-o', '-'):
    if want not in args:
      return f'"{want}" not passed to codex: {args}'
  if args[args.index('-o') + 1] != f'.codex-runs/{f.name}/report.md':
    return f'-o is not the run folder: {args}'
  if '-m' in args:
    return f'-m passed without --model: {args}'
  if 'thread.started' not in (f / 'events.jsonl').read_text(encoding='utf-8'):
    return 'events.jsonl lacks the event stream'
  if 'fake warning' in (f / 'events.jsonl').read_text(encoding='utf-8'):
    return 'stderr mixed into events.jsonl'
  if 'fake final message' not in (f / 'report.md').read_text(encoding='utf-8'):
    return 'report.md is not the final message'
  meta = run_txt(f)
  for key in ('root', 'command', 'model', 'effort', 'sandbox', 'head before', 'start', 'end', 'head after', 'exit'):
    if key not in meta:
      return f'run.txt lacks "{key}": {meta}'
  if meta['effort'] != 'high' or meta['sandbox'] != 'workspace-write' or meta['exit'] != '0':
    return f'run.txt: {meta}'
  if meta['model'] != 'config default':
    return f'model without --model or config: {meta["model"]}'
  if git('status', '--porcelain'):
    return f'the run left files git sees: {git("status", "--porcelain")}'
  return ''


def check_model_and_sandbox():
  code, out = run('--brief', 'brief.md', '--effort', 'xhigh', '--model', 'm-test', '--sandbox', 'read-only')
  if code != 0:
    return f'exit {code}: {out}'
  args = (LOG / 'args').read_text(encoding='utf-8').splitlines()
  if args[args.index('-m') + 1] != 'm-test' or args[args.index('-s') + 1] != 'read-only':
    return f'model or sandbox not passed: {args}'
  meta = run_txt(runs()[0])
  if meta['model'] != 'm-test' or meta['sandbox'] != 'read-only' or meta['effort'] != 'xhigh':
    return f'run.txt: {meta}'
  return ''


def check_exit_code():
  code, out = run('--brief', 'brief.md', '--effort', 'low', FAKE_EXIT='3')
  if code != 3:
    return f'exit {code}, expected codex\'s 3: {out}'
  if run_txt(runs()[0])['exit'] != '3':
    return 'run.txt does not record exit 3'
  return ''


def check_config_model():
  (HOME / 'config.toml').write_text('model = "gpt-test"\n\n[profiles.fast]\nmodel = "other"\n', encoding='utf-8')
  code, out = run('--brief', 'brief.md', '--effort', 'medium')
  if code != 0:
    return f'exit {code}: {out}'
  model = run_txt(runs()[0])['model']
  return '' if model == 'gpt-test (config default)' else f'model: {model}'


def check_profile_model_ignored():
  (HOME / 'config.toml').write_text('[profiles.fast]\nmodel = "other"\n', encoding='utf-8')
  run('--brief', 'brief.md', '--effort', 'medium')
  model = run_txt(runs()[0])['model']
  return '' if model == 'config default' else f'a profile\'s model was taken as the default: {model}'


def check_two_runs():
  run('--brief', 'brief.md', '--effort', 'low', '--label', 'same')
  run('--brief', 'brief.md', '--effort', 'low', '--label', 'same')
  folders = runs()
  return '' if len(folders) == 2 else f'two runs, folders: {folders}'


def check_relative_brief():
  sub = D / 'sub'
  sub.mkdir(exist_ok=True)
  (sub / 'b.md').write_text('brief from a subfolder\n', encoding='utf-8')
  try:
    code, out = run('--brief', 'b.md', '--effort', 'low', cwd=sub)
    if code != 0:
      return f'exit {code}: {out}'
    if (LOG / 'stdin').read_text(encoding='utf-8') != 'brief from a subfolder\n':
      return 'the brief relative to the caller was not the one sent'
    return '' if runs() else 'no run folder in the repo root'
  finally:
    shutil.rmtree(sub)


def check_no_report():
  code, out = run('--brief', 'brief.md', '--effort', 'low', FAKE_NO_REPORT='1')
  if code != 0:
    return f'exit {code}: {out}'
  return '' if 'no final message' in (runs()[0] / 'report.md').read_text(encoding='utf-8') else 'report.md not noted'


try:
  D.mkdir()
  BIN.mkdir()
  fake = BIN / 'codex'
  fake.write_bytes(FAKE.encode('utf-8'))
  fake.chmod(0o755)
  subprocess.run(['git', 'init', '-q', str(D)], check=True)
  git('config', 'user.name', 't')
  git('config', 'user.email', 't@t')
  git('config', 'core.autocrlf', 'false')
  (D / 'scripts').mkdir()
  shutil.copy2(SRC / 'scripts' / 'codex-run.sh', D / 'scripts' / 'codex-run.sh')  # the working copy
  shutil.copy2(SRC / '.gitignore', D / '.gitignore')  # .codex-runs/ must be ignored
  (D / 'brief.md').write_bytes('# Brief\n\nDo one bounded step. Ünïcode stays as is.\n'.encode('utf-8'))
  git('add', '-A')
  git('-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'base')

  # --- refused before anything runs
  case('no --effort', expect_refused('--brief', 'brief.md'))
  case('bad --effort', expect_refused('--brief', 'brief.md', '--effort', 'max'))
  case('full access refused',
       expect_refused('--brief', 'brief.md', '--effort', 'high', '--sandbox', 'danger-full-access'))
  case('no --brief', expect_refused('--effort', 'high'))
  case('missing brief file', expect_refused('--brief', 'nope.md', '--effort', 'high'))
  case('label with a path', expect_refused('--brief', 'brief.md', '--effort', 'high', '--label', '../x'))
  case('unknown argument', expect_refused('--brief', 'brief.md', '--effort', 'high', '--yolo'))
  case('no codex found', expect_refused('--brief', 'brief.md', '--effort', 'high', code=127,
                                        CODEX=(TMP / 'missing' / 'codex').as_posix()))

  # --- runs
  case('dry run writes and starts nothing', check_dry_run)
  case('full run saves brief, events, report and run.txt', check_full_run)
  case('--model and --sandbox read-only passed through', check_model_and_sandbox)
  case('exit code is codex\'s', check_exit_code)
  case('model recorded from the config', check_config_model)
  case('a profile\'s model is not the default', check_profile_model_ignored)
  case('two runs with one label keep both', check_two_runs)
  case('brief relative to the caller', check_relative_brief)
  case('no final message noted', check_no_report)
finally:
  def unlock(func, path, _):
    os.chmod(path, stat.S_IWRITE)
    func(path)
  shutil.rmtree(TMP, onexc=unlock)

print(f'\n{sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
