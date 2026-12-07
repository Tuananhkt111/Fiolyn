"""Claude Code hooks for Fiolyn: rules that were instructions, enforced instead (ADR 0015).

Registered in .claude/settings.json as
  python .claude/hooks/fiolyn_hooks.py <pre-tool|post-tool|stop>
with the hook's JSON on stdin. .codex/hooks.json runs this same file for Codex, which edits files through
apply_patch; only the push check's `ask` doesn't act there (AGENTS.md, ADR 0028).

  pre-tool   Edit / Write / apply_patch: deny a hand edit of docs/reference/openapi.json (it is generated).
             Bash / PowerShell: deny a shell write onto openapi.json (a redirection, Set-Content / Out-File /
             Add-Content / tee, sed -i, a copy or move onto it, a move or delete of it), except the regeneration
             that fetches the app's swagger.json (ADR 0030); deny a hook bypass (`git commit --no-verify` / `-n`,
             `git push --no-verify`, `git -c core.hooksPath=…`); ask before `git push` when gh isn't logged in
             as the repo owner.
  post-tool  Edit / Write / apply_patch on *.cs: report `decimal` on a money or quantity name (ADR 0001).
  stop       When a file docs-lint reads (docs/, README.md, the AI tools' instructions and hook configs) has
             uncommitted changes, docs-lint must pass.

Blocking follows the hook protocol: PreToolUse prints a permissionDecision (deny / ask); PostToolUse and Stop
report through exit code 2 and stderr. A crash in this script never blocks work: it exits 0 (fail open).

FIOLYN_GH_LOGIN overrides the `gh api user` lookup (for the tests).
Tests: python -I -X utf8 .claude/hooks/test_fiolyn_hooks.py
"""
import sys

RAW = None
if __name__ == '__main__':
  RAW = sys.stdin.buffer.read().decode('utf-8', 'replace')
  # Every tool call runs this. One that can't match a rule exits before the imports.
  event_arg = sys.argv[1] if len(sys.argv) > 1 else ''
  if event_arg == 'pre-tool' and 'openapi.json' not in RAW and 'push' not in RAW and 'commit' not in RAW:
    sys.exit(0)
  if event_arg == 'post-tool' and ('decimal' not in RAW or '.cs' not in RAW):
    sys.exit(0)

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OPENAPI = 'docs/reference/openapi.json'
OWNER = 'tuananhkt111'
DOCS_PATHS = ['docs', 'README.md', '.claude/CLAUDE.md', '.claude/settings.json', 'AGENTS.md',
              '.codex']  # what docs-lint reads

# `decimal` (or `decimal?`) followed by a name that says money or quantity: field, property, parameter or local.
MONEY_DECIMAL = re.compile(
  r'\bdecimal\s*\??\s+(?P<name>\w*(?:amount|balance|price|total|quantity|qty)\w*)\b', re.I)
GIT_PUSH = re.compile(r'\bgit(?:\s+-[Cc]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+push\b')
# `git [global options] commit|push <rest of the command, up to the next separator>`.
GIT_HOOKED = re.compile(r'\bgit((?:\s+-[Cc]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*)\s+(commit|push)\b([^\n;|&]*)')
HOOKS_PATH = re.compile(r'-c\s+core\.hookspath\b', re.I)
# A short-option cluster of `git commit`: letters up to the first one that takes a value (-m, -F, -C, -c, -t, -S,
# -u: the rest of the word is that value), so -nm passes as -n, and -uno is -u with "no".
COMMIT_VALUE_FLAGS = set('mFCctSu')
# Codex's apply_patch: a file header, and the line that renames the file above it.
PATCH_FILE = re.compile(r'^\*\*\* (Add|Update|Delete) File: (.+?)\s*$')
PATCH_MOVE = re.compile(r'^\*\*\* Move to: (.+?)\s*$')


# ---------------------------------------------------------------- helpers

def rel(path, cwd=None):
  """The path relative to the repo root (forward slashes), or None when it is outside it."""
  if not path:
    return None
  p = Path(path)
  if not p.is_absolute():
    p = Path(cwd or os.getcwd()) / p
  try:
    return p.resolve().relative_to(ROOT).as_posix()
  except (ValueError, OSError):
    return None


def decide(decision, reason):
  """PreToolUse: deny or ask, with the reason shown to Claude (deny) or the owner (ask)."""
  print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': decision,
                                           'permissionDecisionReason': f'[fiolyn hook] {reason}'}}))
  return 0


def feedback(message):
  """PostToolUse / Stop: exit 2 sends stderr to Claude."""
  print(f'[fiolyn hook] {message}', file=sys.stderr)
  return 2


def run(cmd, timeout=60):
  return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace',
                        timeout=timeout)


def find_bash():
  """Git's bash on Windows (System32\\bash.exe is WSL and can't see this checkout the same way)."""
  if os.name == 'nt':
    git = shutil.which('git')
    if git:
      for up in (Path(git).parent.parent, Path(git).parent.parent.parent):
        candidate = up / 'bin' / 'bash.exe'
        if candidate.is_file():
          return str(candidate)
  return shutil.which('bash')


def gh_login():
  if 'FIOLYN_GH_LOGIN' in os.environ:
    return os.environ['FIOLYN_GH_LOGIN'] or None
  try:
    r = run(['gh', 'api', 'user', '--jq', '.login'], timeout=15)
  except (OSError, subprocess.TimeoutExpired):
    return None
  return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def unquoted(cmd):
  """The command with heredoc bodies, here-strings and quoted text blanked: a commit message saying
  "git push" is data, not a command."""
  text = re.sub(r'<<-?\s*[\'"]?(\w+)[\'"]?[^\n]*\n.*?\n\s*\1\b', '<<DATA', cmd, flags=re.S)
  text = re.sub(r'@([\'"])\r?\n.*?\r?\n\1@', '@DATA', text, flags=re.S)
  return re.sub(r'"[^"]*"|\'[^\']*\'', '""', text)


def patch_text(inp):
  """The patch an apply_patch call carries. Codex puts it in tool_input.command, a string (its hooks docs:
  "Bash and apply_patch use tool_input.command"). A bare string, `input` or `patch`, and the older
  ["apply_patch", "<patch>"] argv are read too, so a change of shape degrades to no check, not a crash."""
  if isinstance(inp, str):
    return inp
  if not isinstance(inp, dict):
    return ''
  for key in ('command', 'input', 'patch'):
    value = inp.get(key)
    if isinstance(value, str):
      return value
    if isinstance(value, list):
      return next((v for v in value if isinstance(v, str) and '*** ' in v), '')
  return ''


def patch_files(text):
  """One {op, path, to, added} per file a patch names: op is add / update / delete, `to` the `*** Move to:`
  destination (or None), and `added` the runs of consecutive `+` lines, each run one string. A line before
  the first file header, or a malformed one, is ignored."""
  files, run = [], None
  for line in text.splitlines():
    header = PATCH_FILE.match(line)
    if header:
      files.append({'op': header.group(1).lower(), 'path': header.group(2), 'to': None, 'added': []})
      run = None
      continue
    move = PATCH_MOVE.match(line)
    if move and files:
      files[-1]['to'] = move.group(1)
      continue
    if files and line.startswith('+'):
      if run is None:
        run = []
        files[-1]['added'].append(run)
      run.append(line[1:])
    else:
      run = None  # a context or `-` line ends the run: `decimal` and a name on lines apart don't match
  for f in files:
    f['added'] = ['\n'.join(r) for r in f['added']]
  return files


# A shell command as statements (split at ; && || & and newlines) of pipeline stages (split at |), each stage its
# words (quotes removed, a quoted part glued to the word it touches) and its output redirection targets.
SHELL_TOKEN = re.compile(r'''(?P<dq>"[^"]*")|(?P<sq>'[^']*')|(?P<dup>[0-9*]?>>?&[0-9-]+)|(?P<redir>&>>?|[0-9*]?>>?\|?)
  |(?P<inp><+)|(?P<sep>\|\||&&|[;&\n])|(?P<pipe>\|)|(?P<word>[^\s"'<>;|&()]+)|[\s()]+''', re.X)
# Heredoc bodies and here-strings are data. The rest of a heredoc's first line is kept: `cat <<EOF > x` writes x.
HEREDOC_BODY = re.compile(r'(<<-?\s*[\'"]?(\w+)[\'"]?)([^\n]*)\n.*?\n\s*\2\b', re.S)
HERE_STRING = re.compile(r'@([\'"])\r?\n.*?\r?\n\1@', re.S)
WRAPPERS = {'sudo', 'env', 'command', 'exec', 'nohup', 'time', '&', '.'}
CD_WORDS = {'cd', 'chdir', 'set-location', 'sl', 'pushd', 'push-location'}
PS_WRITE_WORDS = {'set-content', 'add-content', 'out-file', 'sc', 'ac', 'clear-content', 'tee-object', 'new-item', 'ni'}
COPY_WORDS = {'cp', 'copy', 'copy-item', 'cpi'}
MOVE_WORDS = {'mv', 'move', 'move-item', 'mi', 'rename-item', 'ren', 'rni'}
DELETE_WORDS = {'rm', 'del', 'erase', 'remove-item', 'ri', 'unlink'}
FETCH_WORDS = {'curl', 'wget', 'iwr', 'irm', 'invoke-webrequest', 'invoke-restmethod'}
SWAGGER_URL = re.compile(r'/swagger/\S*swagger\.json', re.I)
PS_SWITCHES = {'-force', '-nonewline', '-append', '-passthru', '-whatif', '-confirm', '-noclobber', '-recurse',
               '-verbose', '-asbytestream'}


def shell_statements(command):
  text = HERE_STRING.sub('@DATA', HEREDOC_BODY.sub(r'\g<1>\g<3>', command))
  statements, stages = [], []
  stage = {'words': [], 'redirs': []}
  pending, glue_to, last_end = None, None, -1
  for m in SHELL_TOKEN.finditer(text):
    kind = m.lastgroup
    if kind in ('dq', 'sq', 'word'):
      value = m.group()[1:-1] if kind != 'word' else m.group()
      if glue_to is not None and m.start() == last_end:
        glue_to[-1] += value  # --output="x" is one word
      else:
        glue_to = stage['redirs'] if pending == 'redir' else [] if pending == 'inp' else stage['words']
        glue_to.append(value)
        pending = None
      last_end = m.end()
      continue
    glue_to = None
    if kind == 'redir':
      pending = 'redir'
    elif kind == 'inp':
      pending = 'inp'
    elif kind in ('pipe', 'sep'):
      stages.append(stage)
      stage = {'words': [], 'redirs': []}
      if kind == 'sep':
        statements.append(stages)
        stages = []
  stages.append(stage)
  statements.append(stages)
  return statements


def command_name(words):
  """The command a stage runs (lower case, no folder, no .exe) and its arguments, wrappers skipped."""
  i = 0
  while i < len(words):
    name = re.split(r'[\\/]', words[i])[-1].lower()
    name = name[:-4] if name.endswith('.exe') else name
    if name in WRAPPERS or (i and '=' in words[i] and not words[i].startswith('-')):
      i += 1
      continue
    return name, words[i + 1:]
  return '', []


def ps_args(args):
  """PowerShell-style ({-param: value}, [positional]): a -Param takes the next word unless it is a switch."""
  params, positional, i = {}, [], 0
  while i < len(args):
    word = args[i]
    if word.startswith('-') and len(word) > 1:
      name, _, value = word.partition(':')
      if value:
        params[name.lower()] = value
      elif name.lower() not in PS_SWITCHES and i + 1 < len(args):
        params[name.lower()] = args[i + 1]
        i += 1
    else:
      positional.append(word)
    i += 1
  return params, positional


def param(params, *names):
  """The value of the first PowerShell parameter given by any unambiguous prefix (two letters or more) of names."""
  return next((v for k, v in params.items() for n in names if len(k) > 2 and n.startswith(k)), None)


def shell_writes_openapi(command, cwd):
  """True when a Bash / PowerShell command writes, moves or deletes docs/reference/openapi.json: a redirection
  onto it, Set-Content / Add-Content / Out-File / Tee-Object / New-Item / tee, sed -i or perl -i, a copy onto it
  (into its folder too), a move of it or onto it, a delete of it, or curl -o / wget -O / -OutFile. A statement that
  fetches the running app's swagger.json is the regeneration and passes. Paths resolve against the event's cwd and
  the command's own cd / Set-Location. A read passes. Not seen: a path in a variable, a glob, python writing it."""
  here = cwd or os.getcwd()

  def norm(p):
    p = p.replace('\\', '/')
    if os.name == 'nt' and re.match(r'/[a-zA-Z]/', p):
      p = f'{p[1]}:{p[2:]}'  # Git Bash's /d/x is D:/x
    return p

  def hits(p, base):
    return bool(p) and not p.startswith(('~', '$')) and rel(norm(p), base) == OPENAPI

  def into_dir(dest, sources, base):
    d = Path(norm(dest)) if Path(norm(dest)).is_absolute() else Path(base) / norm(dest)
    if dest.endswith(('/', '\\')) or d.is_dir():
      return any(hits(f'{d.as_posix()}/{Path(norm(s)).name}', base) for s in sources)
    return False

  for stages in shell_statements(command):
    parsed = [command_name(s['words']) + (s['redirs'],) for s in stages]
    fetch = any(name in FETCH_WORDS and any(SWAGGER_URL.search(a) for a in args) for name, args, _ in parsed)
    for name, args, redirs in parsed:
      if name in CD_WORDS:
        params, positional = ps_args(args)
        target = param(params, '-path', '-literalpath') or (positional[0] if positional else None)
        if target and not target.startswith(('~', '-', '$')):
          here = str(Path(here) / norm(target))
        continue
      bare = [a for a in args if not a.startswith('-')]
      writes = list(redirs)
      if name in PS_WRITE_WORDS:
        params, positional = ps_args(args)
        writes.append(param(params, '-path', '-literalpath', '-filepath') or (positional[0] if positional else None))
      elif name == 'tee':
        writes += bare
      elif name in ('sed', 'perl') and any(re.match(r'-[A-Za-z]*i|--in-place', a) for a in args):
        writes += bare
      elif name in COPY_WORDS | MOVE_WORDS:
        params, _ = ps_args(args)
        dest = param(params, '-destination', '--target-directory') or (args[args.index('-t') + 1]
                                                                       if '-t' in args[:-1] else None)
        sources = [a for a in bare if a != dest]
        if dest is None and len(sources) > 1:
          dest = sources.pop()
        if dest and (hits(dest, here) or into_dir(dest, sources, here)):
          return True
        if name in MOVE_WORDS:
          writes += sources  # moving it away removes it
      elif name in DELETE_WORDS:
        writes += bare
      elif name in FETCH_WORDS:
        for i, a in enumerate(args):
          if a in ('-o', '--output') or (name == 'wget' and a == '-O') or (
              name in ('iwr', 'irm', 'invoke-webrequest', 'invoke-restmethod') and len(a) > 4
              and '-outfile'.startswith(a.lower())):
            writes.append(args[i + 1] if i + 1 < len(args) else None)
          elif a.startswith(('--output=', '--output-document=')):
            writes.append(a.split('=', 1)[1])
          elif re.match(r'-o\S', a) and name == 'curl':
            writes.append(a[2:])
      if not fetch and any(hits(w, here) for w in writes if w):
        return True
  return False


# ---------------------------------------------------------------- PreToolUse

def deny_openapi(paths, cwd):
  if any(rel(p, cwd) == OPENAPI for p in paths):
    return decide('deny', f'{OPENAPI} is generated: never hand-edit it. Regenerate it from the running app '
                          '(command in docs/README.md, "Regenerating openapi.json").')
  return 0


def pre_edit(inp, cwd):
  return deny_openapi([inp.get('file_path') or inp.get('notebook_path')], cwd)


def pre_patch(inp, cwd):
  # Paths only, no content: a patch that adds, updates, deletes or moves openapi.json, from or to it, is a
  # hand edit of it. One guarded file denies the whole patch, which Codex applies all or nothing.
  return deny_openapi([p for f in patch_files(patch_text(inp)) for p in (f['path'], f['to'])], cwd)


def hook_bypass(cmd):
  """What in a command skips the git hooks (scripts/hooks/), or None: `git commit --no-verify` or `-n` (alone or
  in a cluster such as -an), `git push --no-verify`, or `git -c core.hooksPath=…` on a commit or push. Quoted
  text and heredoc bodies are blanked first, so a commit message holding "-n" or "--no-verify" is data."""
  for m in GIT_HOOKED.finditer(unquoted(cmd)):
    if HOOKS_PATH.search(m.group(1)):
      return f'git -c core.hooksPath=… {m.group(2)}'
    for word in m.group(3).split():
      if word == '--':
        break
      if word.split('=')[0].startswith('--no-veri'):
        return f'git {m.group(2)} --no-verify'
      if m.group(2) == 'commit' and re.fullmatch(r'-[A-Za-z]+', word):
        for letter in word[1:]:
          if letter == 'n':
            return 'git commit -n (--no-verify)'
          if letter in COMMIT_VALUE_FLAGS:
            break
  return None


def pre_shell(inp, cwd):
  command = inp.get('command', '')
  if not isinstance(command, str):
    return 0
  bypass = hook_bypass(command)
  if bypass:
    return decide('deny', f'`{bypass}` skips the git hooks (scripts/hooks/). A hook that fires is the rule '
                          'speaking: fix what it reports, never bypass it.')
  if 'openapi.json' in command and shell_writes_openapi(command, cwd):
    return decide('deny', f'This command writes {OPENAPI}, which is generated: never hand-edit it, not even '
                          'through the shell. Regenerate it from the running app (/fiolyn-run --stop-after, or the '
                          'curl in docs/README.md, "Regenerating openapi.json").')
  if not GIT_PUSH.search(unquoted(command)):
    return 0
  login = gh_login()
  if login is None:
    return decide('ask', 'Could not read the gh login (`gh api user --jq .login`). Fiolyn pushes as '
                         'Tuananhkt111: check `gh auth status` before pushing.')
  if login.lower() != OWNER:
    return decide('ask', f'gh is logged in as {login}, but Fiolyn pushes as Tuananhkt111. Run '
                         '`gh auth switch --user Tuananhkt111`, push, then switch back to TuanAnhArent.')
  return 0


# ---------------------------------------------------------------- PostToolUse

def money_decimals(path, texts, cwd):
  """`<file>: `decimal Amount`, ...` for the money or quantity decimals in the text an edit adds, or None."""
  if not path.endswith('.cs'):
    return None
  r = rel(path, cwd)
  if r is not None and '/Migrations/' in f'/{r}':
    return None  # generated
  hits = sorted({m.group(0) for t in texts if isinstance(t, str) for m in MONEY_DECIMAL.finditer(t)})
  return f'{r or path}: {", ".join(f"`{h}`" for h in hits)}' if hits else None


def report_decimals(found):
  found = [f for f in found if f]
  if not found:
    return 0
  return feedback(f'{"; ".join(found)}. Money and quantities are `long`, not `decimal` '
                  '(docs/decisions/0001-money-as-long-not-decimal.md). Change it to `long`, unless the owner has '
                  'confirmed a genuine sub-unit requirement.')


def post_edit(inp, cwd):
  texts = [inp.get('new_string'), inp.get('content')]
  texts += [e.get('new_string') for e in inp.get('edits') or [] if isinstance(e, dict)]
  return report_decimals([money_decimals(inp.get('file_path') or '', texts, cwd)])


def post_patch(inp, cwd):
  # The added lines are all this check needs. Like Edit's new_string, they are the text the edit brings in,
  # so a `decimal` already in the file isn't reported again (ADR 0015); and a `+` line is a whole line, so
  # the type and the name it declares are never split. A moved file is checked under its new path.
  found = [money_decimals(f['to'] or f['path'], f['added'], cwd)
           for f in patch_files(patch_text(inp)) if f['op'] != 'delete']
  return report_decimals(found)


# ---------------------------------------------------------------- Stop

def stop(event):
  if event.get('stop_hook_active'):
    return 0  # one push per turn; never loop
  status = run(['git', 'status', '--porcelain', '--', *DOCS_PATHS])
  if status.returncode != 0 or not status.stdout.strip():
    return 0
  bash = find_bash()
  if not bash:
    return 0  # fail open
  lint = run([bash, 'scripts/docs-lint.sh'], timeout=110)
  if lint.returncode == 0:
    return 0
  fails = '\n'.join(l for l in lint.stdout.splitlines() if 'FAIL' in l)
  return feedback('The docs have uncommitted changes and `bash scripts/docs-lint.sh` fails:\n' + fails +
                  '\nFix what this turn broke. If a failure is in a file you did not touch, tell the owner '
                  'instead of changing it.')


def main():
  # Claude Code reads hook output as UTF-8; Windows' default code page would garble "—".
  sys.stdout.reconfigure(encoding='utf-8')
  sys.stderr.reconfigure(encoding='utf-8')
  event_name = sys.argv[1] if len(sys.argv) > 1 else ''
  raw = RAW if RAW is not None else sys.stdin.read()
  event = json.loads(raw or '{}')
  tool = event.get('tool_name', '')
  inp = event.get('tool_input') or {}
  cwd = event.get('cwd')
  if event_name == 'pre-tool':
    if tool in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit'):
      return pre_edit(inp, cwd)
    if tool == 'apply_patch':
      return pre_patch(inp, cwd)
    if tool in ('Bash', 'PowerShell'):
      return pre_shell(inp, cwd)
  elif event_name == 'post-tool':
    if tool in ('Edit', 'Write', 'MultiEdit'):
      return post_edit(inp, cwd)
    if tool == 'apply_patch':
      return post_patch(inp, cwd)
  elif event_name == 'stop':
    return stop(event)
  return 0


if __name__ == '__main__':
  try:
    sys.exit(main())
  except SystemExit:
    raise
  except Exception as e:  # fail open: a broken hook must never block work
    print(f'[fiolyn hook] internal error, allowed: {e!r}', file=sys.stderr)
    sys.exit(0)
