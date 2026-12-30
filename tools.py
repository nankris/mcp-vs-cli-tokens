"""MCP-style definitions and restricted and OS-isolated CLI runners."""
import ast
import contextlib
import csv
import io
import json
import re
import shlex
import signal
from pathlib import Path

LIMIT = 2000

class ToolError(ValueError):
    pass

class Disallowed(ToolError):
    pass

class Sandbox:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def path(self, value='.'):
        if not isinstance(value, str) or '\x00' in value or Path(value).is_absolute():
            raise ToolError('Path must be relative to the sandbox')
        candidate = (self.root / value).resolve()
        if not candidate.is_relative_to(self.root):
            raise ToolError('Path escapes sandbox')
        return candidate

    def read(self, path):
        return self.path(path).read_text()

    def write(self, path, content):
        self.path(path).write_text(content)
        return 'ok'

    def files(self, path='.'):
        p = self.path(path)
        candidates = [p] if p.is_file() else sorted(p.rglob('*'))
        return [x for x in candidates if x.is_file() and self.path(str(x.relative_to(self.root)))]

    def search(self, path, pattern, regex=False):
        result = []
        for f in self.files(path):
            for i, line in enumerate(f.read_text().splitlines(), 1):
                if (re.search(pattern, line) if regex else pattern in line):
                    result.append({'path': str(f.relative_to(self.root)), 'line': i, 'text': line})
        return result

    def csv_query(self, path, operation='rows', column=None, filter_column=None, filter_value=None, descending=False, limit=100):
        rows = list(csv.DictReader(io.StringIO(self.read(path))))
        if filter_column is not None:
            rows = [r for r in rows if r[filter_column] == str(filter_value)]
        if operation == 'count': return len(rows)
        if operation == 'sum': return sum(float(r[column]) for r in rows)
        if operation in ('max', 'min'): return (max if operation == 'max' else min)(rows, key=lambda r: float(r[column]))
        if operation == 'sort': rows.sort(key=lambda r: float(r[column]), reverse=descending)
        if operation not in ('rows', 'sort'): raise ToolError('Unknown CSV operation')
        return rows[:limit]

    def write_file(self, path, content='', action='write', destination=None):
        if action == 'rename':
            self.path(path).rename(self.path(destination))
        elif action == 'append':
            with self.path(path).open('a') as f: f.write(content)
        elif action == 'write': self.write(path, content)
        else: raise ToolError('Unknown write action')
        return 'ok'

    def invoke(self, name, a):
        if name == 'run': return self.cli(a['command'])
        if name == 'read_file': return self.read(a['path'])
        if name == 'list_dir':
            p = self.path(a.get('path', '.'))
            paths = sorted(p.rglob('*') if a.get('recursive', False) else p.iterdir())
            return [{'path': str(x.relative_to(self.root)), 'type': 'file' if x.is_file() else 'directory', 'bytes': self.path(str(x.relative_to(self.root))).stat().st_size} for x in paths]
        if name == 'search_text': return self.search(**a)
        if name == 'csv_query': return self.csv_query(**a)
        if name == 'write_file': return self.write_file(**a)
        if name == 'file_info':
            p = self.path(a['path']); return {'bytes': p.stat().st_size, 'is_file': p.is_file()}
        if name == 'file_exists': return self.path(a['path']).exists()
        if name == 'copy_file': return self.write(a['destination'], self.read(a['path']))
        if name in ('move_file', 'delete_file'):
            source = self.path(a['path'])
            if not source.is_file(): raise ToolError('Expected a regular file')
            if name == 'move_file': source.rename(self.path(a['destination']))
            else: source.unlink()
            return 'ok'
        if name == 'append_file': return self.write_file(a['path'], a['content'], 'append')
        if name == 'make_directory': self.path(a['path']).mkdir(parents=True, exist_ok=True); return 'ok'
        if name == 'find_files': return [str(p.relative_to(self.root)) for p in self.files(a.get('path', '.')) if p.match(a['pattern'])]
        if name == 'count_files': return sum(1 for p in self.files(a.get('path', '.')) if not a.get('extension') or p.suffix == a['extension'])
        if name == 'csv_headers': return next(csv.reader(io.StringIO(self.read(a['path']))))
        if name == 'csv_count': return self.csv_query(a['path'], 'count')
        if name == 'csv_sum': return self.csv_query(a['path'], 'sum', a['column'], a.get('filter_column'), a.get('filter_value'))
        if name in ('json_get', 'json_sort', 'json_sum'):
            data = json.loads(self.read(a['path']))
            if name == 'json_get':
                for part in a.get('field', '').split('.'):
                    if part: data = data[int(part)] if isinstance(data, list) else data[part]
                return data
            if name == 'json_sort': return sorted(data, key=lambda r:r[a['key']], reverse=a.get('descending', False))
            return sum(row[a['key']] for row in data)
        lines = self.read(a['path']).splitlines()
        if name == 'head_lines': return '\n'.join(lines[:a.get('count', 10)])
        if name == 'tail_lines': return '\n'.join(lines[-a.get('count', 10):])
        if name == 'word_count': return len(self.read(a['path']).split())
        if name == 'line_count': return len(lines)
        if name == 'sort_lines': return '\n'.join(sorted(lines, key=float if a.get('numeric') else None, reverse=a.get('descending', False)))
        if name == 'unique_lines': return list(dict.fromkeys(lines))
        if name == 'compare_files':
            other = self.read(a['other']).splitlines()
            return [i + 1 for i in range(max(len(lines), len(other))) if (lines[i] if i < len(lines) else None) != (other[i] if i < len(other) else None)]
        raise ToolError('Unknown tool')

    def python(self, code, stdin):
        tree = ast.parse(code)
        # No imports other than json/csv, dunder access, dynamic code or host I/O.
        allowed_attrs = {'loads', 'dumps', 'load', 'DictReader', 'reader', 'read', 'write', 'split', 'splitlines', 'strip', 'join', 'items', 'keys', 'values', 'get', 'sort', 'append', 'count', 'startswith', 'endswith', 'lower', 'upper'}
        forbidden = {'eval', 'exec', 'compile', 'globals', 'locals', 'vars', 'getattr', 'setattr', 'delattr', 'type', 'object', 'input', 'breakpoint', '__builtins__', 'help', 'exit'}
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if not isinstance(node, ast.Import) or any(n.name not in ('json', 'csv') or n.asname for n in node.names): raise Disallowed('Only import json and import csv are allowed')
            if isinstance(node, ast.Name) and (node.id.startswith('_') or node.id in forbidden): raise Disallowed('Forbidden Python name')
            if isinstance(node, ast.Attribute) and (node.attr not in allowed_attrs or not isinstance(node.ctx, ast.Load)): raise Disallowed('Forbidden Python attribute')
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Global, ast.Nonlocal)): raise Disallowed('Unsupported Python construct')
        def safe_open(path, mode='r', **kwargs):
            if mode not in ('r', 'w', 'a'): raise Disallowed('Unsupported open mode')
            return self.path(path).open(mode, encoding='utf-8')
        def safe_import(name, *args, **kwargs):
            if name == 'json': return json
            if name == 'csv': return csv
            raise Disallowed('Forbidden import')
        out = io.StringIO()
        builtins = dict(print=print, open=safe_open, len=len, sum=sum, sorted=sorted, min=min, max=max, int=int, float=float, str=str, list=list, dict=dict, set=set, tuple=tuple, enumerate=enumerate, range=range, zip=zip, abs=abs, round=round, __import__=safe_import)
        with contextlib.redirect_stdout(out):
            exec(compile(tree, '<sandbox-cli>', 'exec'), {'__builtins__': builtins, 'stdin': stdin, 'rename': lambda source, destination: self.write_file(source, action='rename', destination=destination)})
        return out.getvalue()

    def cli(self, command):
        lexer = shlex.shlex(command, posix=True, punctuation_chars='|;&<>')
        lexer.whitespace_split = True
        lexer.commenters = ''
        tokens = list(lexer)
        stages, stage = [], []
        for token in tokens:
            if token == '|':
                if not stage: raise Disallowed('Empty pipeline stage')
                stages.append(stage); stage = []
            elif token in (';', '&', '&&', '||', '>', '>>', '<', '<<', ';;', '|&'):
                raise Disallowed('Shell control and redirection are disallowed')
            else: stage.append(token)
        if not stage: raise Disallowed('Empty command')
        stages.append(stage)
        output = ''
        for stage in stages:
            output = self.command(stage, output)
        return output

    def command(self, parts, stdin):
        cmd, args = parts[0], parts[1:]
        allowed = {'ls', 'cat', 'head', 'tail', 'wc', 'grep', 'sort', 'uniq', 'cut', 'awk', 'find', 'python3'}
        if cmd not in allowed: raise Disallowed('Command is not allowlisted')
        if cmd == 'python3':
            if len(args) != 2 or args[0] != '-c': raise Disallowed('Use python3 -c CODE')
            return self.python(args[1], stdin)
        if cmd == 'ls':
            recursive = '-R' in args
            paths = [x for x in args if not x.startswith('-')] or ['.']
            if any(x.startswith('-') and x not in ('-R', '-a', '-l', '-1') for x in args): raise Disallowed('Unsupported ls option')
            return '\n'.join(str(p.relative_to(self.root)) for path in paths for p in sorted(self.path(path).rglob('*') if recursive else self.path(path).iterdir())) + '\n'
        if cmd == 'find':
            path = args.pop(0) if args and not args[0].startswith('-') else '.'
            pattern, empty = '*', False
            while args:
                flag = args.pop(0)
                if flag == '-type' and args and args.pop(0) == 'f': pass
                elif flag == '-name' and args: pattern = args.pop(0)
                elif flag == '-empty': empty = True
                elif flag == '-print': pass
                else: raise Disallowed('Unsupported find option')
            return ''.join(str(p.relative_to(self.root)) + '\n' for p in self.files(path) if p.match(pattern) and (not empty or p.stat().st_size == 0))
        if cmd == 'awk':
            sep = None
            if args and args[0].startswith('-F'): sep = args.pop(0)[2:] or args.pop(0)
            if not args: raise ToolError('Missing awk program')
            program = args.pop(0)
            content = ''.join(self.read(p) for p in args) if args else stdin
            if program.strip() == 'END {print NR}': return str(len(content.splitlines())) + '\n'
            match = re.fullmatch(r'\{\s*print\s+\$(\d+)\s*\}', program)
            if not match: raise Disallowed('awk supports {print $N} and END {print NR}; use python3 for aggregation')
            n = int(match[1]); return '\n'.join(line if n == 0 else (line.split(sep)[n-1] if len(line.split(sep)) >= n else '') for line in content.splitlines()) + '\n'
        flags, paths = [], []
        pattern = None
        number, delimiter, fields = 10, '\t', None
        while args:
            arg = args.pop(0)
            if arg == '--': paths.extend(args); break
            if cmd in ('head', 'tail') and arg == '-n': number = int(args.pop(0)); continue
            if cmd == 'cut' and (arg.startswith('-d') or arg.startswith('-f')):
                value = arg[2:] or args.pop(0)
                if arg[1] == 'd': delimiter = value
                else: fields = [int(x) for x in value.split(',')]
                continue
            if arg.startswith('-'):
                permitted = {'cat': set(), 'head': set(), 'tail': set(), 'wc': {'-l','-w','-c'}, 'grep': {'-n','-c','-l','-r','-R','-i','-F','-x'}, 'sort': {'-n','-r','-u','-nr','-rn'}, 'uniq': {'-c'}, 'cut': set()}[cmd]
                if arg not in permitted: raise Disallowed('Unsupported command option')
                flags.append(arg)
            elif cmd == 'grep' and pattern is None: pattern = arg
            else: paths.append(arg)
        if cmd == 'grep':
            if pattern is None: raise ToolError('Missing grep pattern')
            sources = [(str(f.relative_to(self.root)), f.read_text()) for p in paths for f in (self.files(p) if '-r' in flags or '-R' in flags else [self.path(p)])] if paths else [('', stdin)]
            result = []
            for path, content in sources:
                matches = []
                for i, line in enumerate(content.splitlines(), 1):
                    hay, needle = (line.lower(), pattern.lower()) if '-i' in flags else (line, pattern)
                    found = hay == needle if '-x' in flags else needle in hay if '-F' in flags else re.search(needle, hay)
                    if found: matches.append((i, line))
                if '-c' in flags: result.append((path + ':' if len(sources)>1 else '') + str(len(matches)))
                elif '-l' in flags:
                    if matches: result.append(path)
                else:
                    result.extend((path + ':' if len(sources)>1 else '') + (str(i)+':' if '-n' in flags else '') + line for i, line in matches)
            return '\n'.join(result) + ('\n' if result else '')
        content = ''.join(self.read(p) for p in paths) if paths else stdin
        lines = content.splitlines()
        if cmd == 'cat': return content
        if cmd == 'head': lines = lines[:number]
        if cmd == 'tail': lines = lines[-number:] if number else []
        if cmd == 'wc':
            return str(len(lines) if '-l' in flags else len(content.split()) if '-w' in flags else len(content.encode()) if '-c' in flags else f'{len(lines)} {len(content.split())} {len(content.encode())}') + '\n'
        if cmd == 'sort':
            lines = sorted(lines, key=float if any('n' in f for f in flags) else None, reverse=any('r' in f for f in flags))
            if '-u' in flags: lines = list(dict.fromkeys(lines))
        if cmd == 'uniq':
            groups = []
            for line in lines:
                if groups and groups[-1][1] == line: groups[-1][0] += 1
                else: groups.append([1, line])
            lines = [f'{n} {line}' if '-c' in flags else line for n, line in groups]
        if cmd == 'cut':
            if not fields: raise ToolError('cut requires -f')
            lines = [delimiter.join(line.split(delimiter)[n-1] for n in fields if 0 < n <= len(line.split(delimiter))) for line in lines]
        return '\n'.join(lines) + ('\n' if lines else '')

S = lambda description: {'type': 'string', 'description': description}
I = lambda description: {'type': 'integer', 'description': description, 'minimum': 0}
B = lambda description: {'type': 'boolean', 'description': description}
P = S('Relative path within the task sandbox; absolute paths and traversal outside it are rejected.')

def definition(name, description, props, required):
    return {'type': 'function', 'function': {'name': name, 'description': description, 'parameters': {'type': 'object', 'properties': props, 'required': required, 'additionalProperties': False}}}

DEFINITIONS = [
    definition('read_file', 'Read a UTF-8 text, JSON, CSV, or log file. Returns its contents, truncated to 2000 characters.', {'path':P}, ['path']),
    definition('list_dir', 'List directory entries with relative paths, file types and byte sizes. Optionally traverse subdirectories.', {'path':P, 'recursive':B('Include descendants recursively.')}, []),
    definition('search_text', 'Search files in a directory or one file; return matching path, one-based line number and text.', {'path':P, 'pattern':S('Literal substring, or regular expression when regex=true.'), 'regex':B('Interpret pattern as a regular expression.')}, ['path','pattern']),
    definition('csv_query', 'Query a CSV with a header row. Filter by equality, aggregate a numeric column, or return/sort rows.', {'path':P, 'operation':{'type':'string','enum':['rows','count','sum','min','max','sort']}, 'column':S('Numeric column to aggregate or sort.'), 'filter_column':S('Column for equality filter.'), 'filter_value':S('Value to match.'), 'descending':B('Sort descending.'), 'limit':I('Maximum returned rows.')}, ['path']),
    definition('write_file', 'Write or append UTF-8 content, or rename a file to destination. Rename removes the original path.', {'path':P,'content':S('Exact text to write.'),'action':{'type':'string','enum':['write','append','rename']},'destination':P}, ['path']),
]
for name, desc, props, required in [
    ('file_info','Inspect a file size in bytes and whether it is a regular file.',{},[]),
    ('file_exists','Test whether a relative file or directory exists.',{},[]),
    ('copy_file','Copy UTF-8 file contents to another sandbox path.',{'destination':P},['destination']),
    ('delete_file','Remove one regular file.',{},[]),
    ('move_file','Rename a file, preserving its contents and removing the original.',{'destination':P},['destination']),
    ('append_file','Append exact UTF-8 content to a file.',{'content':S('Text to append.')},['content']),
    ('make_directory','Create a directory and any missing parents.',{},[]),
    ('find_files','Find regular files recursively matching a glob pattern.',{'pattern':S('Glob such as *.txt.')},['pattern']),
    ('count_files','Count regular files recursively, optionally by extension.',{'extension':S('Suffix including dot, such as .txt.')},[]),
    ('csv_headers','Read the header column names from a CSV.',{},[]),
    ('csv_count','Count CSV records excluding the header.',{},[]),
    ('csv_sum','Sum a numeric CSV column with an optional equality filter.',{'column':S('Numeric column name.'),'filter_column':S('Column to filter.'),'filter_value':S('Exact value.')},['column']),
    ('json_get','Read a JSON value selected by a dotted field path; numeric components index arrays.',{'field':S('Dotted field path, e.g. service.port; empty selects all.')},[]),
    ('json_sort','Sort a JSON array of objects by a field.',{'key':S('Object field to sort by.'),'descending':B('Largest or latest first.')},['key']),
    ('json_sum','Sum a numeric field across a JSON array of objects.',{'key':S('Numeric field name.')},['key']),
    ('head_lines','Return the first count lines of a text file.',{'count':I('Number of lines, default 10.')},[]),
    ('tail_lines','Return the last count lines of a text file.',{'count':I('Number of lines, default 10.')},[]),
    ('word_count','Count whitespace-separated words in a file.',{},[]),
    ('line_count','Count lines in a text file.',{},[]),
    ('sort_lines','Sort text lines lexically or numerically.',{'numeric':B('Compare numeric values.'),'descending':B('Descending order.')},[]),
    ('unique_lines','Return distinct lines in first-occurrence order.',{},[]),
    ('compare_files','Return one-based line numbers that differ between two text files.',{'other':P},['other']),
]:
    DEFINITIONS.append(definition(name, desc, {'path':P, **props}, ['path'] + required))

CLI = definition('run', 'Run sandbox commands: ls cat head tail wc grep sort uniq cut awk find; pipes allowed.\npython3 -c supports json/csv imports, safe open(relative_path), stdin, and rename(source,destination).\nNo shell, network, redirection or other commands; 5s timeout; output limited to 2000 chars.', {'command':S('Allowlisted command line; quote Python code and patterns with shell-style quotes.')}, ['command'])

SHELL = definition('run', 'Run Bash in the task directory. Supports pipelines, redirection, grep, find, diff, awk, sed, jq, python3 -c, mv, rm and other Unix utilities. No network. 5s timeout, 2000 characters of combined output.', {'command':S('Bash command using relative task paths.')}, ['command'])
MINIMAL = {'read_file', 'list_dir', 'search_text', 'csv_query', 'write_file', 'move_file', 'delete_file'}

def definitions(arm):
    if arm == 'cli': return [CLI]
    if arm == 'cli-unrestricted': return [SHELL]
    if arm == 'mcp-minimal': return [d for d in DEFINITIONS if d['function']['name'] in MINIMAL]
    if arm == 'mcp-full': return DEFINITIONS
    raise ToolError('Unknown arm')

def validate(schema, args):
    if not isinstance(args, dict): raise ToolError('Arguments must be an object')
    if set(args) - set(schema['properties']): raise ToolError('Unknown argument')
    if set(schema['required']) - set(args): raise ToolError('Missing required argument')
    for key, value in args.items():
        prop = schema['properties'][key]
        typ = prop['type']
        if not ((typ == 'string' and isinstance(value,str)) or (typ == 'integer' and type(value) is int) or (typ == 'boolean' and type(value) is bool)): raise ToolError('Wrong argument type')
        if 'enum' in prop and value not in prop['enum']: raise ToolError('Invalid enum value')
        if 'minimum' in prop and value < prop['minimum']: raise ToolError('Value below minimum')

def execute(sandbox, arm, name, args):
    def timeout(*_): raise TimeoutError('Tool exceeded 5 seconds')
    old = signal.signal(signal.SIGALRM, timeout)
    if arm != 'cli-unrestricted': signal.setitimer(signal.ITIMER_REAL, 5)
    try:
        mapping = {x['function']['name']:x['function']['parameters'] for x in definitions(arm)}
        if name not in mapping: raise ToolError('Unknown tool for this arm')
        validate(mapping[name], args)
        if arm == 'cli-unrestricted':
            from shell_jail import run_shell
            status, result = run_shell(sandbox.root, args['command'], LIMIT)
            if status:
                return f'Exit {status}: {result}'[:LIMIT], 'command_failed'
        else:
            result = sandbox.invoke(name, args)
        result = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        return result[:LIMIT], None
    except Exception as exc:
        kind = 'disallowed_command' if isinstance(exc, Disallowed) else 'timeout' if isinstance(exc, TimeoutError) else 'bad_tool_call'
        return (f'ERROR {kind}: {exc}')[:LIMIT], kind
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
