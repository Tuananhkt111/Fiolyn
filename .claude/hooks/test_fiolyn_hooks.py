"""Exercises fiolyn_hooks.py case by case, on a scratch clone of this repo (the Stop check reads git state).

Usage: python -I -X utf8 .claude/hooks/test_fiolyn_hooks.py
Exit code 0 when every case passes. The clone lives in a temp folder and is removed afterwards.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent.parent
TMP = Path(tempfile.mkdtemp(prefix='fiolyn-hooks-'))
D = TMP / 'repo'
# Run from a git hook (pre-push), git's own variables would point every command below at the real repo.
for var in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_PREFIX'):
  os.environ.pop(var, None)
# safe.directory: a checkout owned by another account (a second Windows profile, a CI container) is "dubious" to
# git, and the clone would fail before any case runs. The clone itself is ours.
subprocess.run(['git', '-c', 'safe.directory=*', 'clone', '-q', '--no-hardlinks', str(SRC), str(D)], check=True)
(D / '.claude' / 'hooks').mkdir(parents=True, exist_ok=True)
HOOK = D / '.claude' / 'hooks' / 'fiolyn_hooks.py'
shutil.copy2(SRC / '.claude' / 'hooks' / 'fiolyn_hooks.py', HOOK)  # the working copy, committed or not
subprocess.run(['git', '-C', str(D), 'add', '-A'], check=True)
subprocess.run(['git', '-C', str(D), '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=t', '-c', 'user.email=t@t',
                'commit', '-qm', 'test: hook under test', '--allow-empty'], check=True)
OPENAPI = str(D / 'docs' / 'reference' / 'openapi.json')
results = []


def run(event, payload, env=None, raw=None):
  r = subprocess.run([sys.executable, str(HOOK), event], input=raw if raw is not None else json.dumps(payload),
                     capture_output=True, text=True, encoding='utf-8', env={**os.environ, **(env or {})})
  decision = None
  if r.stdout.strip().startswith('{'):
    decision = json.loads(r.stdout)['hookSpecificOutput']['permissionDecision']
  return r.returncode, decision, (r.stdout + r.stderr).strip()


def case(name, event, payload, expect, env=None, raw=None):
  code, decision, out = run(event, payload, env, raw)
  got = decision or ('exit2' if code == 2 else 'pass' if code == 0 else f'exit{code}')
  ok = got == expect
  results.append(ok)
  print(f'{"OK  " if ok else "FAIL"} {name}: expected {expect}, got {got}' + ('' if ok else f'\n     {out[:400]}'))


def pre(tool, inp):
  return {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': inp, 'cwd': str(D)}


def post(tool, inp):
  return {'hook_event_name': 'PostToolUse', 'tool_name': tool, 'tool_input': inp, 'cwd': str(D), 'tool_response': {}}


def stop(active=False):
  return {'hook_event_name': 'Stop', 'cwd': str(D), 'stop_hook_active': active}


owner = {'FIOLYN_GH_LOGIN': 'Tuananhkt111'}
other = {'FIOLYN_GH_LOGIN': 'TuanAnhArent'}
unknown = {'FIOLYN_GH_LOGIN': ''}

try:
  # --- openapi.json is generated
  case('edit openapi.json', 'pre-tool', pre('Edit', {'file_path': OPENAPI, 'old_string': 'a', 'new_string': 'b'}), 'deny')
  case('write openapi.json', 'pre-tool', pre('Write', {'file_path': OPENAPI, 'content': '{}'}), 'deny')
  case('edit openapi.json, relative path', 'pre-tool',
       pre('Edit', {'file_path': 'docs/reference/openapi.json', 'old_string': 'a', 'new_string': 'b'}), 'deny')
  case('edit another reference doc', 'pre-tool',
       pre('Edit', {'file_path': str(D / 'docs' / 'reference' / 'auth.md'), 'old_string': 'a', 'new_string': 'b'}), 'pass')
  case('openapi.json outside this repo', 'pre-tool',
       pre('Write', {'file_path': str(TMP / 'docs' / 'reference' / 'openapi.json'), 'content': '{}'}), 'pass')
  case('regenerating with curl is allowed', 'pre-tool',
       pre('Bash', {'command': 'curl -s http://localhost:5027/swagger/v1/swagger.json > docs/reference/openapi.json'}), 'pass')

  # --- openapi.json: a shell write is a hand edit too (ADR 0030)
  shell_writes = [
    ('Bash', 'redirect', 'echo {} > docs/reference/openapi.json'),
    ('Bash', 'append', 'echo x >> docs/reference/openapi.json'),
    ('Bash', 'redirect, absolute path', f'echo {{}} > "{OPENAPI}"'),
    ('Bash', 'redirect after cd', 'cd docs/reference && echo {} >openapi.json'),
    ('Bash', 'heredoc onto it', "cat <<'EOF' > docs/reference/openapi.json\n{}\nEOF"),
    ('Bash', 'tee', 'echo {} | tee docs/reference/openapi.json'),
    ('Bash', 'sed -i', "sed -i 's/a/b/' docs/reference/openapi.json"),
    ('Bash', 'cp onto it', 'cp /tmp/x.json docs/reference/openapi.json'),
    ('Bash', 'cp into its folder', 'cp build/openapi.json docs/reference/'),
    ('Bash', 'mv it away', 'mv docs/reference/openapi.json docs/reference/old.json'),
    ('Bash', 'rm', 'rm -f docs/reference/openapi.json'),
    ('Bash', 'curl from elsewhere', 'curl -s https://example.com/x.json > docs/reference/openapi.json'),
    ('Bash', 'curl -o from elsewhere', 'curl -s -o docs/reference/openapi.json https://example.com/x.json'),
    ('PowerShell', 'Set-Content, backslashes', "Set-Content docs\\reference\\openapi.json '{}'"),
    ('PowerShell', 'Set-Content -Path', 'Set-Content -Path "docs/reference/openapi.json" -Value \'{}\''),
    ('PowerShell', 'Out-File -FilePath', "'{}' | Out-File -FilePath docs/reference/openapi.json -Encoding utf8"),
    ('PowerShell', 'Add-Content', "Add-Content docs/reference/openapi.json 'x'"),
    ('PowerShell', 'redirect', "'{}' > docs\\reference\\openapi.json"),
    ('PowerShell', 'here-string piped to Set-Content', "@'\n{}\n'@ | Set-Content docs/reference/openapi.json"),
    ('PowerShell', 'Copy-Item -Destination', 'Copy-Item draft.json -Destination docs/reference/openapi.json -Force'),
    ('PowerShell', 'Move-Item onto it', 'Move-Item draft.json docs/reference/openapi.json'),
    ('PowerShell', 'Remove-Item', 'Remove-Item -Path docs/reference/openapi.json'),
  ]
  for tool, name, command in shell_writes:
    case(f'shell write: {tool} {name}', 'pre-tool', pre(tool, {'command': command}), 'deny')
  shell_reads = [
    ('Bash', 'cat into a pipe', 'cat docs/reference/openapi.json | python -m json.tool'),
    ('Bash', 'copy it away', 'cp docs/reference/openapi.json /tmp/before.json'),
    ('Bash', 'git diff into a file', 'git diff -- docs/reference/openapi.json > /tmp/openapi.diff'),
    ('Bash', 'redirect onto another openapi.json', 'echo {} > build/openapi.json'),
    ('Bash', 'regenerating with curl -o', 'curl -s http://localhost:5027/swagger/v1/swagger.json -o docs/reference/openapi.json'),
    ('Bash', 'regenerating through jq', 'curl -s http://localhost:5027/swagger/v1/swagger.json | jq . > docs/reference/openapi.json'),
    ('Bash', 'write in a heredoc body is data', "cat > notes.md <<'EOF'\necho {} > docs/reference/openapi.json\nEOF"),
    ('Bash', 'commit message naming it', 'git commit -m "docs: rm docs/reference/openapi.json > x"'),
    ('PowerShell', 'Get-Content', 'Get-Content docs/reference/openapi.json | ConvertFrom-Json'),
    ('PowerShell', 'Set-Content of another file from it',
     'Set-Content -Path out.json -Value (Get-Content docs/reference/openapi.json)'),
    ('PowerShell', 'regenerating with Invoke-RestMethod',
     'Invoke-RestMethod http://localhost:5027/swagger/v1/swagger.json | ConvertTo-Json -Depth 100 '
     '| Set-Content docs/reference/openapi.json'),
  ]
  for tool, name, command in shell_reads:
    case(f'shell read: {tool} {name}', 'pre-tool', pre(tool, {'command': command}), 'pass', owner)

  # --- the git hooks are never bypassed
  bypasses = [
    ('Bash', 'commit --no-verify', 'git commit --no-verify -m "x"'),
    ('Bash', 'commit -n', 'git commit -n -m "x"'),
    ('Bash', 'commit -anm', 'git commit -anm "x"'),
    ('Bash', 'commit --no-verify abbreviated', 'git commit --no-veri -m x'),
    ('Bash', 'commit after add', 'git add -A && git commit -qn -m x'),
    ('Bash', '-c core.hooksPath', 'git -c core.hooksPath=/dev/null commit -m x'),
    ('PowerShell', 'push --no-verify', 'git push --no-verify origin HEAD'),
    ('PowerShell', 'git -C <dir> commit --no-verify', 'git -C "D:\\x" commit --no-verify -m x'),
  ]
  for tool, name, command in bypasses:
    case(f'hook bypass: {tool} {name}', 'pre-tool', pre(tool, {'command': command}), 'deny', owner)
  not_bypasses = [
    ('Bash', 'plain commit', 'git commit -m "x"'),
    ('Bash', '"-n" and "--no-verify" inside the message', 'git commit -m "docs: never use -n or --no-verify"'),
    ('Bash', 'message in a heredoc', "git commit -F - <<'EOF'\nnever git commit -n\nEOF"),
    ('Bash', 'commit -uno (untracked-files=no)', 'git commit -uno -m x'),
    ('Bash', 'commit -m with n in the value', 'git commit -mnote'),
    ('Bash', 'push -n is a dry run', 'git push -n'),
    ('Bash', 'git log -n', 'git log -n 3 --format=%s'),
  ]
  for tool, name, command in not_bypasses:
    case(f'not a bypass: {tool} {name}', 'pre-tool', pre(tool, {'command': command}), 'pass', owner)

  # --- git push from the right account
  case('push as another account', 'pre-tool', pre('Bash', {'command': 'git push -u origin ci/verify-gate'}), 'ask', other)
  case('push as the owner', 'pre-tool', pre('Bash', {'command': 'git push'}), 'pass', owner)
  case('push, login unknown', 'pre-tool', pre('Bash', {'command': 'git push'}), 'ask', unknown)
  case('git -C <dir> push in PowerShell', 'pre-tool', pre('PowerShell', {'command': 'git -C "D:\\x" push origin master'}),
       'ask', other)
  case('push after another command', 'pre-tool', pre('Bash', {'command': 'git status && git push --force-with-lease'}),
       'ask', other)
  case('"push" inside a commit message', 'pre-tool', pre('Bash', {'command': 'git commit -m "docs: git push rules"'}),
       'pass', other)
  case('"git push" inside a heredoc', 'pre-tool',
       pre('Bash', {'command': "cat > notes.txt <<'EOF'\ngit push origin master\nEOF"}), 'pass', other)
  case('gh pr create is not a push', 'pre-tool', pre('Bash', {'command': 'gh pr create --title x'}), 'pass', other)
  case('git status (fast exit)', 'pre-tool', pre('Bash', {'command': 'git status'}), 'pass', other)

  # --- money as long
  cs = str(D / 'Fiolyn' / 'Data' / 'Entities' / 'Tmp.cs')
  case('decimal Amount property (Write)', 'post-tool',
       post('Write', {'file_path': cs, 'content': 'public class T\n{\n  public decimal Amount { get; set; }\n}\n'}), 'exit2')
  case('decimal? UnitPrice parameter (Edit)', 'post-tool',
       post('Edit', {'file_path': cs, 'old_string': 'x', 'new_string': 'public record R( decimal? UnitPrice, long Id );'}),
       'exit2')
  case('decimal local total', 'post-tool',
       post('Edit', {'file_path': cs, 'old_string': 'x', 'new_string': 'decimal total = 0;'}), 'exit2')
  case('decimal _balance field (MultiEdit)', 'post-tool',
       post('MultiEdit', {'file_path': cs, 'edits': [{'old_string': 'a', 'new_string': 'private decimal _balance;'}]}),
       'exit2')
  case('decimal Quantity in a test file', 'post-tool',
       post('Edit', {'file_path': str(D / 'Fiolyn.Tests' / 'X.cs'), 'old_string': 'x', 'new_string': 'decimal Quantity;'}),
       'exit2')
  case('decimal Percentage is fine', 'post-tool',
       post('Edit', {'file_path': cs, 'old_string': 'x', 'new_string': 'public decimal Percentage { get; init; }'}), 'pass')
  case('long Amount is fine', 'post-tool',
       post('Edit', {'file_path': cs, 'old_string': 'x', 'new_string': 'public long Amount { get; set; } // not decimal'}),
       'pass')
  case('"decimal" in a comment', 'post-tool',
       post('Edit', {'file_path': cs, 'old_string': 'x', 'new_string': '// rounded to 2 decimal places'}), 'pass')
  case('decimal Amount in Markdown', 'post-tool',
       post('Write', {'file_path': str(D / 'docs' / 'x.md'), 'content': 'decimal Amount'}), 'pass')
  case('decimal Amount in a migration', 'post-tool',
       post('Write', {'file_path': str(D / 'Fiolyn' / 'Data' / 'Migrations' / 'M.cs'), 'content': 'decimal Amount'}), 'pass')

  # --- Codex: the same two checks on apply_patch, whose patch is tool_input.command
  def patch(*body):
    return {'command': '\n'.join(['*** Begin Patch', *body, '*** End Patch']) + '\n'}

  case('patch updates openapi.json', 'pre-tool',
       pre('apply_patch', patch('*** Update File: docs/reference/openapi.json', '@@', '-  "a": 1', '+  "a": 2')), 'deny')
  case('patch updates openapi.json, absolute path', 'pre-tool',
       pre('apply_patch', patch(f'*** Update File: {OPENAPI}', '@@', '-a', '+b')), 'deny')
  case('patch deletes openapi.json', 'pre-tool',
       pre('apply_patch', patch('*** Delete File: docs/reference/openapi.json')), 'deny')
  case('patch touching only allowed files', 'pre-tool',
       pre('apply_patch', patch('*** Update File: docs/reference/auth.md', '@@', '-a', '+see openapi.json',
                                '*** Add File: Fiolyn/X.cs', '+class X {}')), 'pass')
  case('multi-file patch, one file guarded', 'pre-tool',
       pre('apply_patch', patch('*** Add File: docs/guides/x.md', '+x',
                                '*** Update File: docs/reference/openapi.json', '@@', '-a', '+b',
                                '*** Delete File: docs/old.md')), 'deny')
  case('patch moves a file onto openapi.json', 'pre-tool',
       pre('apply_patch', patch('*** Update File: docs/reference/draft.json', '*** Move to: docs/reference/openapi.json',
                                '@@', '-a', '+b')), 'deny')
  case('patch moves openapi.json away', 'pre-tool',
       pre('apply_patch', patch('*** Update File: docs/reference/openapi.json', '*** Move to: docs/reference/old.json')),
       'deny')
  case('patch as a bare string', 'pre-tool',
       pre('apply_patch', patch('*** Delete File: docs/reference/openapi.json')['command']), 'deny')
  case('patch as an apply_patch argv', 'pre-tool',
       pre('apply_patch', {'command': ['apply_patch', patch('*** Delete File: docs/reference/openapi.json')['command']]}),
       'deny')
  case('empty patch', 'pre-tool', pre('apply_patch', {'command': ''}), 'pass')
  case('patch with no file header', 'pre-tool',
       pre('apply_patch', {'command': '*** Begin Patch\n+docs/reference/openapi.json\n*** End Patch'}), 'pass')
  case('patch with no tool_input', 'pre-tool', None, 'pass', raw=json.dumps(
       {'hook_event_name': 'PreToolUse', 'tool_name': 'apply_patch', 'cwd': str(D), 'note': 'openapi.json'}))
  case('patch with an unreadable tool_input', 'pre-tool', pre('apply_patch', {'command': 42, 'x': 'openapi.json'}),
       'pass')

  case('patch adds a file with decimal Amount', 'post-tool',
       post('apply_patch', patch('*** Add File: Fiolyn/Data/Entities/Tmp.cs', '+public class T', '+{',
                                 '+  public decimal Amount { get; set; }', '+}')), 'exit2')
  case('patch adds decimal? UnitPrice to a record', 'post-tool',
       post('apply_patch', patch('*** Update File: Fiolyn/Dtos/R.cs', '@@ namespace X;',
                                 '-public record R( long Id );', '+public record R( decimal? UnitPrice, long Id );')),
       'exit2')
  case('patch moves a file out of Migrations and adds decimal total', 'post-tool',
       post('apply_patch', patch('*** Update File: Fiolyn/Data/Migrations/Tmp.cs', '*** Move to: Fiolyn/Services/Tmp.cs',
                                 '@@', '+decimal total = 0;')), 'exit2')
  case('patch moves a file into Migrations', 'post-tool',
       post('apply_patch', patch('*** Update File: Fiolyn/Services/Tmp.cs', '*** Move to: Fiolyn/Data/Migrations/Tmp.cs',
                                 '@@', '+decimal total = 0;')), 'pass')
  case('patch, decimal only on context and removed lines', 'post-tool',
       post('apply_patch', patch('*** Update File: Fiolyn/X.cs', '@@', ' decimal Amount;', '-decimal Total;',
                                 '+long Total;')), 'pass')
  case('patch, decimal and the name on lines apart', 'post-tool',
       post('apply_patch', patch('*** Update File: Fiolyn/X.cs', '@@', '+// rounded to 2 decimal', ' x', '+Amount = 1;')),
       'pass')
  case('patch adds decimal Percentage', 'post-tool',
       post('apply_patch', patch('*** Add File: Fiolyn/X.cs', '+public decimal Percentage { get; init; }')), 'pass')
  case('patch adds decimal Amount to Markdown only', 'post-tool',
       post('apply_patch', patch('*** Add File: docs/x.md', '+decimal Amount', '*** Add File: Fiolyn/Y.cs', '+long Id;')),
       'pass')
  case('malformed patch after the edit', 'post-tool',
       post('apply_patch', {'command': '+decimal Amount in X.cs\n*** Update File:'}), 'pass')

  # --- Stop: docs-lint when the docs changed
  case('stop, clean tree', 'stop', stop(), 'pass')
  code_file = D / 'Fiolyn' / 'Program.cs'
  code_file.write_text(code_file.read_text(encoding='utf-8') + '\n// touched\n', encoding='utf-8')
  case('stop, code changed only', 'stop', stop(), 'pass')
  guide = D / 'docs' / 'guides' / 'deployment.md'
  guide.write_text(guide.read_text(encoding='utf-8') + '\nSee [nothing](nope.md).\n', encoding='utf-8')
  case('stop, docs changed and lint fails', 'stop', stop(), 'exit2')
  case('stop, lint fails but the hook already fired', 'stop', stop(active=True), 'pass')
  subprocess.run(['git', '-C', str(D), 'checkout', '-q', '--', 'docs/guides/deployment.md'], check=True)
  guide.write_text(guide.read_text(encoding='utf-8') + '\nA clean line.\n', encoding='utf-8')
  case('stop, docs changed and lint passes', 'stop', stop(), 'pass')
  subprocess.run(['git', '-C', str(D), 'checkout', '-q', '--', 'docs/guides/deployment.md'], check=True)
  hooks_json = D / '.codex' / 'hooks.json'
  hooks_json.write_text(hooks_json.read_text(encoding='utf-8').replace('fiolyn_hooks.py', 'gone.py'), encoding='utf-8')
  case('stop, .codex/hooks.json names a missing file', 'stop', stop(), 'exit2')
  subprocess.run(['git', '-C', str(D), 'checkout', '-q', '--', '.codex/hooks.json'], check=True)

  # --- fail open
  case('malformed input fails open', 'pre-tool', None, 'pass', raw='{not json push')
finally:
  def unlock(func, path, _):
    os.chmod(path, stat.S_IWRITE)
    func(path)
  shutil.rmtree(TMP, onexc=unlock)

print(f'\n{sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
