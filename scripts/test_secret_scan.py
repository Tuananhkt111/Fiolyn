"""Exercises scripts/secret-scan.sh case by case, in a scratch git repo.

Usage: python -I -X utf8 scripts/test_secret_scan.py
Exit code 0 when every case passes. The fake keys are built from pieces, so this file matches no pattern itself.
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix='fiolyn-secret-scan-'))
D = TMP / 'repo'
for var in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_PREFIX'):  # set when a git hook runs this
  os.environ.pop(var, None)
results = []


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


def scan():
  r = subprocess.run([BASH, 'scripts/secret-scan.sh'], cwd=D, capture_output=True, text=True, encoding='utf-8')
  return r.returncode, r.stdout + r.stderr


def case(name, files, expect, secret=None, staged_only=None):
  """Stage `files` ({path: text or bytes}) on a clean index, scan, and expect 'deny' or 'pass'. `staged_only`
  ({path: text}) is written to the working tree after staging, so the scan must read the staged blob."""
  git('reset', '-q', '--hard')
  git('clean', '-qfd')
  for path, text in files.items():
    p = D / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
  git('add', '-A')
  for path, text in (staged_only or {}).items():
    (D / path).write_text(text, encoding='utf-8')
  code, out = scan()
  got = 'deny' if code == 1 else 'pass' if code == 0 else f'exit{code}'
  ok = got == expect and (secret is None or secret not in out)
  results.append(ok)
  print(f'{"OK  " if ok else "FAIL"} {name}: expected {expect}, got {got}' + ('' if ok else f'\n     {out[:400]}'))


# Fake values in the shape of each kind of secret (built, never written whole in this file).
A36 = 'aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3hJ5'
GH = 'gh' + 'p_' + A36 + 'xy'
PAT = 'github' + '_pat_' + '11ABCDEFG0' + A36 + 'q' * 20
TG = '1234567890' + ':' + 'AAH' + A36[:32]
GOOGLE = 'AI' + 'za' + 'Sy' + A36[:33]
NOTION = 'nt' + 'n_' + A36 + 'abcdefgh'
JWT = 'ey' + 'JhbGciOiJIUzI1NiJ9' + '.' + 'ey' + 'JzdWIiOiIxMjM0NTYifQ' + '.' + 'sig'
KEY = '-----BEGIN ' + 'RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\n-----END RSA PRIVATE KEY-----\n'
BEARER = 'Bea' + 'rer ' + A36
CONN = 'Host=db.example.com;Username=app;Pass' + 'word=Hunter2Hunter2;Database=fiolyn'
URI = 'postgresql://app:' + 'S3cretValue' + '@db.example.com/fiolyn'

try:
  D.mkdir()
  subprocess.run(['git', 'init', '-q', str(D)], check=True)
  git('config', 'user.name', 't')
  git('config', 'user.email', 't@t')
  git('config', 'core.autocrlf', 'false')
  (D / 'scripts').mkdir()
  shutil.copy2(SRC / 'scripts' / 'secret-scan.sh', D / 'scripts' / 'secret-scan.sh')  # the working copy
  (D / 'README.md').write_text('# scratch\n', encoding='utf-8')
  git('add', '-A')
  git('-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'base')

  # --- denied
  case('private key', {'keys/id_rsa': KEY}, 'deny')
  case('GitHub classic token', {'a.cs': f'var t = "{GH}";\n'}, 'deny', GH)
  case('GitHub fine-grained token', {'a.json': f'{{"token": "{PAT}"}}\n'}, 'deny', PAT)
  case('Telegram bot token', {'appsettings.json': f'{{"BotToken": "{TG}"}}\n'}, 'deny', TG)
  case('Google API key', {'a.ts': f'const k = "{GOOGLE}";\n'}, 'deny', GOOGLE)
  case('Notion token', {'a.md': f'token: {NOTION}\n'}, 'deny', NOTION)
  case('JWT literal', {'Fiolyn.Tests/X.cs': f'var jwt = "{JWT}";\n'}, 'deny', JWT)
  case('Bearer literal', {'a.sh': f'curl -H "Authorization: {BEARER}" x\n'}, 'deny', A36)
  case('connection string with a password', {'appsettings.json': f'{{"Db": "{CONN}"}}\n'}, 'deny', 'Hunter2')
  case('connection URI with a password', {'a.yml': f'url: {URI}\n'}, 'deny', 'S3cretValue')
  case('one finding among clean files', {'a.md': 'clean\n', 'b.cs': f'// {GH}\n'}, 'deny')
  case('staged secret, clean working tree', {'a.cs': f'"{GH}"\n'}, 'deny', staged_only={'a.cs': 'clean\n'})

  # --- passed
  case('clean change', {'a.cs': 'public long Amount { get; set; }\n'}, 'pass')
  case('nothing staged', {}, 'pass')
  case('clean staged, secret only in the working tree', {'a.cs': 'clean\n'}, 'pass', staged_only={'a.cs': f'"{GH}"\n'})
  case('secret-scan: allow on the line', {'a.cs': f'var t = "{GH}"; // secret-scan: allow\n'}, 'pass')
  case('binary file', {'a.bin': b'\x00\x01' + GH.encode() + b'\x00'}, 'pass')
  case('placeholders', {'docs/a.md': '\n'.join([
    'Authorization: Bearer <ACCESS_TOKEN>',
    '-H "Authorization: Bearer ${{ secrets.NORTHFLANK_API_TOKEN }}"',
    'Authorization: Bearer $TOKEN',
    'Bearer test',
    '"NeonDatabaseUrl": "postgresql://user:' + 'password' + '@host/database?sslmode=require"',
    'Host=localhost;Username=postgres;Pass' + 'word=<password>',
    'Pass' + 'word=${DB_PASSWORD}',
    'Pass' + 'word=' + 'changeme',
    'https://example.com/path',
    '"BotToken": "<bot-token>"',
  ]) + '\n'}, 'pass')
finally:
  def unlock(func, path, _):
    os.chmod(path, stat.S_IWRITE)
    func(path)
  shutil.rmtree(TMP, onexc=unlock)

print(f'\n{sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
