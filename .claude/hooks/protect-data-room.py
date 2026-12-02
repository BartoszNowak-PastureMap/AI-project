#!/usr/bin/env python3
"""PreToolUse hook: block writes to and deletions of anything under ledgerline-data-room/.

Reading is always allowed. Only these are blocked:
- Edit / Write / MultiEdit / NotebookEdit on a file inside the data room.
- Bash commands that would write or delete inside it:
  * output redirections (>, >>, &>, >|, <>) whose target is inside it;
  * file-changing commands (rm, mv, cp, ln, touch, tee, mkdir, chmod, sed -i, dd of=, rsync, git rm/checkout, ...)
    whose target is inside it. Recursive deletes, moves and permission changes also count when they target a
    folder that CONTAINS the data room (rm -rf ., mv ~/AI-project ..., git clean -x, find . -delete);
  * inline code (python -c, heredocs, bash -c, node -e, ...) that names the data room AND uses a write or delete
    call (open(..., 'w'), shutil.rmtree, os.remove, .to_csv, fs.writeFile, ...). Script files run by an
    interpreter (python3 script.py) are not scanned; shell scripts (bash x.sh) are analysed like commands.
Paths are resolved against the working directory, following `cd` inside the command, ~, $HOME and globs.

It guards against accidents, not against deliberate evasion: a path built at run time inside a script is not seen.

Self-test: python3 .claude/hooks/protect-data-room.py --selftest
"""
import fnmatch
import glob
import json
import os
import re
import shlex
import sys

PROTECTED_NAME = 'ledgerline-data-room'
ROOT = os.environ.get('CLAUDE_PROJECT_DIR') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROTECTED = os.path.realpath(os.path.join(ROOT, PROTECTED_NAME))

OPERATORS = {';', '&&', '||', '|', '|&', '&', '(', ')', ';;', '\n'}
WRITE_REDIRECTS = {'>', '>>', '>|', '&>', '&>>', '<>', '>&'}
READ_REDIRECTS = {'<', '<&'}
WRAPPERS = {'sudo', 'doas', 'env', 'nice', 'nohup', 'time', 'command', 'exec', 'builtin', 'stdbuf', 'ionice',
            'timeout', 'caffeinate'}
DELETE_CMDS = {'rm', 'unlink', 'rmdir', 'shred', 'srm', 'trash', 'trash-put', 'gio'}
TARGET_ALL_CMDS = {'touch', 'truncate', 'mkdir', 'mkfifo', 'mknod', 'tee', 'setfacl', 'chattr', 'xattr'}
DEST_CMDS = {'cp', 'install', 'ln', 'scp', 'rsync'}
MODE_CMDS = {'chmod', 'chown', 'chgrp'}
SHELLS = {'sh', 'bash', 'zsh', 'dash', 'ksh', 'fish'}
INTERPRETERS = ('python', 'node', 'perl', 'ruby', 'php', 'rscript', 'deno', 'bun', 'pypy')
MUTATING_WORDS = DELETE_CMDS | TARGET_ALL_CMDS | DEST_CMDS | MODE_CMDS | {'mv', 'dd', 'sed', 'perl', 'git', 'patch'}

# Write or delete calls in inline code (Python, Node, Perl, Ruby, R). Only matter when the code names the data room.
CODE_WRITE = re.compile(r'''
    ['"](?:w|a|x|r\+|w\+|a\+|wb|ab|xb|wt|at|xt|rb\+|r\+b|wb\+|w\+b|ab\+|a\+b)['"]          # file mode for writing
  | \bmode\s*=\s*['"][rwaxbt+]*[wax+]
  | \.write_(?:text|bytes)\s*\(
  | \bos\.(?:remove|unlink|rmdir|removedirs|rename|renames|replace|mkdir|makedirs|chmod|chown|truncate|link|symlink|utime|mkfifo)\b
  | \bshutil\.(?:rmtree|move|copy\w*|chown)\b
  | \.(?:unlink|rmdir|rename|replace|touch|mkdir|chmod|symlink_to|hardlink_to)\s*\(
  | \.to_(?:csv|excel|json|parquet|pickle|feather|hdf|xml|stata|sql)\s*\(
  | \b(?:np|numpy)\.(?:save|savez|savetxt)\w*\s*\(
  | \b(?:writeFile|appendFile|unlink|rmSync|rmdir|rename|mkdir|copyFile|truncate|createWriteStream|chmod|chown|symlink|cpSync|rm)(?:Sync)?\s*\(
  | \bopen\s*\(?\s*(?:my\s+)?[\$\w]*\s*,?\s*['"]\s*(?:>|\+<|\+>)
  | \b(?:File\.(?:write|delete|rename|unlink)|FileUtils\.\w+|file\.remove|unlink\s*\(|write\.csv|saveRDS)
  | \b(?:subprocess|os\.system|os\.popen|child_process|execSync|spawnSync|system\s*\()
''', re.X)


class Blocked(Exception):
    pass


# --------------------------------------------------------------------------- paths
def inside(path):
    return path == PROTECTED or path.startswith(PROTECTED + os.sep)


def contains(path):
    """True if deleting/moving `path` recursively would take the data room with it."""
    return path == os.sep or PROTECTED.startswith(path.rstrip(os.sep) + os.sep)


def resolve(word, cwd, env):
    """Shell word -> list of absolute paths. Returns None if it cannot be resolved (an unknown variable or
    command substitution)."""
    w = word
    if w.startswith('~'):
        w = os.path.expanduser(w)
    w = os.path.expandvars(re.sub(r'\$\{?PWD\}?', cwd, w)) if '$' in w else w
    if '$' in w or '`' in w:
        return None
    base = os.path.join(cwd, w)
    if any(c in w for c in '*?['):
        hits = glob.glob(base)
        if hits:
            return [os.path.realpath(h) for h in hits]
        # No match yet (e.g. a file that would be created): judge the pattern's folder.
        return [os.path.realpath(os.path.dirname(base))] if fnmatch.fnmatch(PROTECTED, os.path.dirname(base)) or \
            inside(os.path.realpath(os.path.dirname(base))) else [os.path.realpath(base)]
    return [os.path.realpath(base)]


class Checker:
    def __init__(self, cmd_text):
        self.text = cmd_text
        self.mentions = PROTECTED_NAME in cmd_text or PROTECTED in cmd_text

    def check_paths(self, words, cwd, env, why, recursive=False):
        for w in words:
            paths = resolve(w, cwd, env)
            if paths is None:
                if self.mentions:
                    raise Blocked(f'{why}: cannot tell where "{w}" points, and the command names the data room')
                continue
            for p in paths:
                if inside(p) or (recursive and contains(p)):
                    raise Blocked(f'{why} {p}')


# --------------------------------------------------------------------------- parsing
HEREDOC = re.compile(r'<<(-?)[ \t]*([\'"]?)([A-Za-z_][\w.-]*)\2')


def split_heredocs(text):
    """Removes heredoc bodies from the text. Returns (text without bodies, [bodies in order])."""
    bodies, out_lines = [], []
    lines = text.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i]
        out_lines.append(line)
        i += 1
        for m in HEREDOC.finditer(line):
            strip_tabs, delim = m.group(1) == '-', m.group(3)
            body = []
            while i < len(lines):
                candidate = lines[i].lstrip('\t') if strip_tabs else lines[i]
                i += 1
                if candidate == delim:
                    break
                body.append(lines[i - 1])
            bodies.append('\n'.join(body))
    return '\n'.join(out_lines), bodies


def tokenize(text):
    text = text.replace('\\\n', ' ').replace('\n', '\n;')
    lex = shlex.shlex(text, posix=True, punctuation_chars='();<>|&')
    lex.whitespace_split = True
    return list(lex)


def is_op(tok):
    return tok and all(c in '();<>|&' for c in tok)


def segments(tokens):
    """Yields (words, redirects[(op, target)], stdin_words) per simple command."""
    words, redirs = [], []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if is_op(t) and t in OPERATORS:
            if words or redirs:
                yield words, redirs
            words, redirs = [], []
        elif is_op(t):
            target = tokens[i + 1] if i + 1 < len(tokens) else ''
            redirs.append((t, target))
            i += 1
        else:
            words.append(t)
        i += 1
    if words or redirs:
        yield words, redirs


def strip_prefix(words):
    """Drops VAR=value assignments and wrappers such as sudo, env, timeout."""
    i = 0
    while i < len(words):
        w = words[i]
        if re.match(r'^[A-Za-z_]\w*=', w):
            i += 1
            continue
        base = os.path.basename(w)
        if base in WRAPPERS:
            i += 1
            while i < len(words) and (words[i].startswith('-') or re.match(r'^[A-Za-z_]\w*=', words[i])):
                i += 1
            if base == 'timeout' and i < len(words) and re.match(r'^[\d.]+[smhd]?$', words[i]):
                i += 1
            continue
        break
    return words[i:]


def operands(args, value_opts=()):
    """Non-option arguments. Options in value_opts take the next word as their value."""
    out, i, only = [], 0, False
    while i < len(args):
        a = args[i]
        if only or not a.startswith('-') or a == '-':
            out.append(a)
        elif a == '--':
            only = True
        elif a in value_opts:
            i += 1
        i += 1
    return out


def has_flag(args, short, long=()):
    for a in args:
        if a == '--':
            break
        if a.startswith('--'):
            if a.split('=')[0] in long:
                return True
        elif a.startswith('-') and any(c in a[1:] for c in short):
            return True
    return False


# --------------------------------------------------------------------------- analysis
def analyse_bash(text, cwd, checker, depth=0):
    if depth > 5:
        return cwd
    env = dict(os.environ, HOME=os.path.expanduser('~'), CLAUDE_PROJECT_DIR=ROOT)
    body_text, bodies = split_heredocs(text)
    bodies = list(bodies)
    for words, redirs in segments(tokenize(body_text)):
        stdin_code = []
        for op, target in redirs:
            if op in WRITE_REDIRECTS:
                if op == '>&' and (target.isdigit() or target == '-'):
                    continue
                checker.check_paths([target], cwd, env, 'writes (redirect) to')
            elif op == '<<':
                if bodies:
                    stdin_code.append(bodies.pop(0))
            elif op == '<<<':
                stdin_code.append(target)
        words = strip_prefix(words)
        if not words:
            continue
        cwd = analyse_command(words, cwd, env, checker, stdin_code, depth)
    return cwd


def check_code(code, cwd, checker, kind):
    named = PROTECTED_NAME in code or PROTECTED in code or inside(cwd)
    if named and CODE_WRITE.search(code):
        raise Blocked(f'{kind} names the data room and contains a write or delete call '
                      f'({CODE_WRITE.search(code).group(0).strip()})')


def analyse_command(words, cwd, env, checker, stdin_code, depth):
    name = os.path.basename(words[0])
    args = words[1:]
    ops = operands(args)

    if name in ('cd', 'pushd'):
        target = ops[0] if ops else '~'
        paths = resolve(target, cwd, env)
        return paths[0] if paths else cwd

    if name in DELETE_CMDS:
        checker.check_paths(ops, cwd, env, f'{name} deletes', recursive=True)
    elif name == 'mv':
        tdir = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-t', '--target-directory')]
        checker.check_paths(operands(args, ('-t', '--target-directory', '-S', '--suffix')) + tdir, cwd, env,
                            'mv moves or overwrites', recursive=True)
    elif name in DEST_CMDS:
        tdir = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-t', '--target-directory')]
        tdir += [a.split('=', 1)[1] for a in args if a.startswith('--target-directory=')]
        o = operands(args, ('-t', '--target-directory', '-S', '--suffix', '-e', '--rsh', '-m', '--mode',
                            '-o', '--owner', '-g', '--group', '--exclude', '--include', '--filter'))
        dest = tdir or o[-1:]
        deleting = name == 'rsync' and any(a.startswith('--delete') or a == '--remove-source-files' for a in args)
        checker.check_paths(dest, cwd, env, f'{name} writes to', recursive=deleting)
        if name == 'rsync' and '--remove-source-files' in args:
            checker.check_paths(o[:-1], cwd, env, 'rsync removes source', recursive=True)
    elif name in TARGET_ALL_CMDS:
        checker.check_paths(operands(args, ('-s', '--size', '-r', '--reference', '-m', '--mode')), cwd, env,
                            f'{name} writes')
    elif name in MODE_CMDS:
        rec = has_flag(args, 'R', ('--recursive',))
        checker.check_paths(ops[1:], cwd, env, f'{name} changes', recursive=rec)
    elif name == 'dd':
        checker.check_paths([a[3:] for a in args if a.startswith('of=')], cwd, env, 'dd writes')
    elif name in ('sed', 'gsed') and (has_flag(args, 'i', ('--in-place',)) or
                                       any(a.startswith('-i') or a.startswith('--in-place') for a in args)):
        checker.check_paths(operands(args, ('-e', '-f', '--expression', '--file')), cwd, env, 'sed -i edits')
    elif name == 'patch':
        checker.check_paths(operands(args, ('-p', '-i', '--input', '-d', '--directory')) +
                            [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-o', '--output')], cwd, env,
                            'patch edits')
        if inside(cwd):
            raise Blocked('patch run inside the data room')
    elif name == 'tar' and has_flag(args, 'x', ('--extract', '--get')):
        cdir = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-C', '--directory')]
        checker.check_paths(cdir or ['.'], cwd, env, 'tar extracts into')
    elif name == 'unzip':
        ddir = [args[i + 1] for i, a in enumerate(args[:-1]) if a == '-d']
        checker.check_paths(ddir or ['.'], cwd, env, 'unzip extracts into')
    elif name == 'find':
        analyse_find(args, cwd, env, checker)
    elif name == 'xargs':
        inner = strip_prefix(operands(args, ('-I', '-i', '-n', '-P', '-L', '-d', '-E', '-s', '-a')))
        if inner and os.path.basename(inner[0]) in MUTATING_WORDS and (checker.mentions or inside(cwd)):
            raise Blocked(f'xargs {inner[0]} on paths that come from a command naming the data room')
    elif name == 'git':
        analyse_git(args, cwd, env, checker)
    elif name in SHELLS:
        if '-c' in args and args.index('-c') + 1 < len(args):
            analyse_bash(args[args.index('-c') + 1], cwd, checker, depth + 1)
        else:
            for code in stdin_code:
                analyse_bash(code, cwd, checker, depth + 1)
            for script in ops[:1]:
                scan_shell_script(script, cwd, env, depth)
    elif name == 'eval':
        analyse_bash(' '.join(args), cwd, checker, depth + 1)
    elif name == 'perl' or name.lower().startswith(INTERPRETERS):
        if name == 'perl' and any(a.startswith('-i') or (a.startswith('-') and not a.startswith('--') and 'i' in a[1:]
                                                          and 'e' not in a[1:a.index('i') + 1]) for a in args):
            checker.check_paths(operands(args, ('-e', '-E', '-M', '-I')), cwd, env, 'perl -i edits')
        inline = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-c', '-e', '-E', '--eval', '-p', '--print')]
        # Inline code only. Script files are not scanned: a script that reads the data room and writes its
        # results elsewhere (radar/run_daily.py) would otherwise be blocked.
        for code in inline + stdin_code:
            check_code(code, cwd, checker, f'{name} code')
    return cwd


def analyse_find(args, cwd, env, checker):
    starts = []
    for a in args:
        if a.startswith('-') or a in ('(', '!', ')'):
            break
        starts.append(a)
    starts = starts or ['.']
    exec_cmds = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-exec', '-execdir', '-ok', '-okdir')]
    deleting = '-delete' in args or any(os.path.basename(c) in MUTATING_WORDS for c in exec_cmds)
    if deleting:
        checker.check_paths(starts, cwd, env, 'find deletes or changes files under', recursive=True)
    outs = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-fprint', '-fprint0', '-fprintf', '-fls')]
    checker.check_paths(outs, cwd, env, 'find writes to')


def analyse_git(args, cwd, env, checker):
    i = 0
    while i < len(args) and args[i].startswith('-'):
        if args[i] == '-C' and i + 1 < len(args):
            p = resolve(args[i + 1], cwd, env)
            cwd = p[0] if p else cwd
            i += 1
        i += 1
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1:]
    paths = operands(rest, ('-m', '-b', '-B', '--source', '-s', '-o'))
    if sub == 'clean' and has_flag(rest, 'xX'):
        checker.check_paths(paths or ['.'], cwd, env, 'git clean -x deletes ignored files under', recursive=True)
    elif sub in ('rm', 'mv', 'checkout', 'restore', 'clean', 'apply', 'stash'):
        checker.check_paths(paths, cwd, env, f'git {sub} changes', recursive=sub in ('rm', 'mv', 'clean'))
        if inside(cwd):
            raise Blocked(f'git {sub} run inside the data room')


def scan_shell_script(path_word, cwd, env, depth):
    """bash script.sh: analyse the script's commands the same way."""
    paths = resolve(path_word, cwd, env)
    if not paths or not os.path.isfile(paths[0]) or os.path.getsize(paths[0]) > 1_000_000:
        return
    try:
        code = open(paths[0], encoding='utf-8', errors='replace').read()
    except OSError:
        return
    analyse_bash(code, cwd, Checker(code), depth + 1)


# --------------------------------------------------------------------------- entry points
def check_tool(tool, inp, cwd):
    """Raises Blocked if the tool call would write to or delete from the data room."""
    if tool in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit'):
        path = inp.get('file_path') or inp.get('notebook_path')
        if path:
            p = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
            if inside(p):
                raise Blocked(f'{tool} on {path}')
    elif tool == 'Bash':
        cmd = inp.get('command', '') or ''
        try:
            analyse_bash(cmd, os.path.realpath(cwd), Checker(cmd))
        except Blocked:
            raise
        except Exception:  # unparsable (e.g. unbalanced quotes): fall back to a cautious check
            if (PROTECTED_NAME in cmd or PROTECTED in cmd) and re.search(
                    r'\b(rm|rmdir|mv|cp|touch|truncate|shred|tee|ln|mkdir|chmod|chown|dd|unlink)\b|>|-i\b', cmd):
                raise Blocked('could not parse the command, and it names the data room next to a write or delete')


def main():
    data = json.load(sys.stdin)
    cwd = data.get('cwd') or ROOT
    try:
        check_tool(data.get('tool_name', ''), data.get('tool_input', {}) or {}, cwd)
    except Blocked as e:
        print(f'BLOCKED: {e}. ({PROTECTED_NAME}/ is read-only for Claude: reading is fine, writing or deleting is not.)',
              file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


def selftest():
    D = PROTECTED_NAME
    home = os.path.expanduser('~')
    allow = [
        f'head -3 {D}/customers/customers.csv',
        f'cd {ROOT} && wc -l {D}/finance/*.csv',
        f'cd {ROOT} && for f in customers/*.csv; do head -3 "{D}/$f" | cut -c1-400; done',
        f'grep -n x {D}/docs/icp.md 2>/dev/null',
        f'cat {D}/README.md > /tmp/x.md',
        f'cp {D}/docs/icp.md /tmp/icp.md',
        f'python3 -c "import csv; print(len(open(\'{D}/sales/leads.csv\').readlines()))"',
        f"python3 - <<'EOF'\nimport csv\nprint(open('{D}/README.md').read()[:100])\nEOF",
        f'python3 radar/sanitise_tickets.py {D}/support/tickets.csv /tmp/t.csv',
        f'find {D} -name "*.csv" | wc -l',
        f'ls -la {home}/AI-project {ROOT}',
        f'echo "rm {D}/x"',
        'rm -rf radar/out && git status && git diff',
        f'sed -n 1,5p {D}/docs/icp.md',
        f'diff {D}/README.md README.md',
        f'cd {D} && ls && cat README.md | head',
        'python3 -c "print(3 > 2)" && echo done > /tmp/done.txt',
        f'.venv/bin/python -m unittest discover radar/tests 2>&1 | tail -3',
    ]
    block = [
        f'rm {D}/README.md',
        f'rm -rf {ROOT}',
        'rm -rf .',
        f'mv {D}/README.md /tmp/',
        f'cp /tmp/x {D}/README.md',
        f'echo hi > {D}/README.md',
        f'echo hi >> {D}/new.txt',
        f'cd {D} && echo x > README.md',
        f'cd {D}; rm README.md',
        f"sed -i 's/a/b/' {D}/docs/icp.md",
        f'touch {D}/x',
        f'echo x | tee {D}/x',
        f'find {D} -name "*.csv" -delete',
        'find . -name "*.csv" -exec rm {} \\;',
        f'python3 -c "open(\'{D}/x.csv\',\'w\').write(\'a\')"',
        f"python3 - <<'EOF'\nimport shutil\nshutil.rmtree('{D}')\nEOF",
        f'bash -c "rm -f {D}/README.md"',
        f'chmod -R 777 {D}',
        'git clean -fdx',
        f'dd if=/dev/zero of={D}/x',
        f'sudo rm {D}/README.md',
        f'rm {D}/*.md',
        f'ln -s /tmp/x {D}/link',
        f'mkdir {D}/new',
        f'find {D} -name x | xargs rm',
        f"perl -pi -e 's/a/b/' {D}/docs/icp.md",
        f'truncate -s 0 {D}/README.md',
        'rsync -a --delete /tmp/empty/ ./',
        f'D={D}; rm $D/README.md',
        f'echo ok\nrm {D}/README.md',
        f'echo ok # comment\nrm {D}/README.md',
        f'git rm -r --cached {D}',
    ]
    fails = []
    for cmd in allow:
        try:
            check_tool('Bash', {'command': cmd}, ROOT)
        except Blocked as e:
            fails.append(f'wrongly blocked: {cmd!r} ({e})')
    for cmd in block:
        try:
            check_tool('Bash', {'command': cmd}, ROOT)
            fails.append(f'not blocked: {cmd!r}')
        except Blocked:
            pass
    for path, should in ((f'{D}/README.md', True), ('README.md', False), (f'radar/../{D}/x', True)):
        try:
            check_tool('Write', {'file_path': path}, ROOT)
            if should:
                fails.append(f'Write not blocked: {path}')
        except Blocked:
            if not should:
                fails.append(f'Write wrongly blocked: {path}')
    print('\n'.join(fails) or f'selftest OK: {len(allow)} reads allowed, {len(block)} writes/deletes blocked')
    return not fails


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(0 if selftest() else 1)
    main()
