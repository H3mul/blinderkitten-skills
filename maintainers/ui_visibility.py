"""Extract which parameters the BlinderKitten UI hides, as small programs.

The app hides parameters with `member->hideInEditor = <bool expr>;`, in the constructor (always) or in a
function such as Task::updateDisplay (depending on other parameters), and resets them with `member->setValue(lit)`.
We compile each function that assigns hideInEditor to a JSON program the skill CLI can evaluate:

  stmt := ['hide', var, expr] | ['setv', var, literal] | ['let', name, expr] | ['if', expr, [stmt], [stmt]]
  expr := ['or'|'and', a, b] | ['not', a] | ['eq'|'ne', a, b] | ['lit', v] | ['p', var, mode] | ['id', name] | ['unk']
  mode := data | key | bool | num   (getValue/getValueData -> data, getValueKey -> key)

Anything not understood becomes ['unk'] and evaluates to "unknown" (never to a false certainty).
"""
import re

OPERAND = r'(\w+)\s*->\s*(getValueDataAsEnum\s*<[^>]*>|getValueData|getValueKey|getValue|stringValue|boolValue|intValue|floatValue)\s*\(\s*\)(?:\s*\.\s*toString\s*\(\s*\))?'
TOK = re.compile(r'\s*(?:(&&|\|\|)|(==|!=)|(!)|(\()|(\))|("(?:[^"\\]|\\.)*")|(-?\d+(?:\.\d+)?f?)|' + OPERAND + r'|([A-Za-z_]\w*))')
MODES = {'getValue': 'data', 'getValueData': 'data', 'stringValue': 'data', 'getValueKey': 'key', 'boolValue': 'bool', 'intValue': 'num', 'floatValue': 'num'}


def tokenize(s):
    s = s.strip()
    i, out = 0, []
    while i < len(s):
        m = TOK.match(s, i)
        if not m or m.end() == i:
            return None
        g = m.groups()
        if g[0]: out.append(('op', g[0]))
        elif g[1]: out.append(('cmp', g[1]))
        elif g[2]: out.append(('not', '!'))
        elif g[3]: out.append(('(', '('))
        elif g[4]: out.append((')', ')'))
        elif g[5]: out.append(('lit', bytes(g[5][1:-1], 'utf-8').decode('unicode_escape')))
        elif g[6]: out.append(('lit', float(g[6].rstrip('f')) if '.' in g[6] or g[6].endswith('f') else int(g[6])))
        elif g[7]:
            fn = re.sub(r'\s*<.*', '', g[8]).strip()
            out.append(('p', (g[7], MODES.get(fn, 'data'))))
        elif g[9]: out.append(('id', g[9]))
        i = m.end()
    return out


def compile_expr(s):
    toks = tokenize(s)
    if toks is None:
        return ['unk']
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else (None, None)

    def take():
        pos[0] += 1
        return toks[pos[0] - 1]

    def p_or():
        a = p_and()
        while peek() == ('op', '||'):
            take(); a = ['or', a, p_and()]
        return a

    def p_and():
        a = p_cmp()
        while peek() == ('op', '&&'):
            take(); a = ['and', a, p_cmp()]
        return a

    def p_cmp():
        a = p_un()
        if peek()[0] == 'cmp':
            op = take()[1]
            return ['eq' if op == '==' else 'ne', a, p_un()]
        return a

    def p_un():
        if peek()[0] == 'not':
            take(); return ['not', p_un()]
        return p_pr()

    def p_pr():
        k, v = peek()
        if k is None:
            raise ValueError
        take()
        if k == '(':
            a = p_or()
            if take()[0] != ')':
                raise ValueError
            return a
        if k == 'lit': return ['lit', v]
        if k == 'p': return ['p', v[0], v[1]]
        if k == 'id': return ['lit', True] if v == 'true' else ['lit', False] if v == 'false' else ['id', v]
        raise ValueError

    try:
        r = p_or()
        return r if pos[0] == len(toks) else ['unk']
    except (ValueError, IndexError):
        return ['unk']


def match(s, i, o, c):
    d = 0
    while i < len(s):
        if s[i] == o: d += 1
        elif s[i] == c:
            d -= 1
            if d == 0: return i
        elif s[i] == '"':
            i += 1
            while i < len(s) and s[i] != '"':
                i += 2 if s[i] == '\\' else 1
        i += 1
    return len(s) - 1


HIDE = re.compile(r'(\w+)\s*(?:->|\.)\s*hideInEditor\s*=\s*([^;]+);')
SETV = re.compile(r'(\w+)\s*->\s*setValue\s*\(\s*("(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?f?|true|false)\s*(?:,[^)]*)?\)\s*;')
LET = re.compile(r'(?:const\s+)?(?!return\b|else\b|delete\b|case\b)[\w:]+(?:<[^>]*>)?[\s&\*]+(\w+)\s*=\s*([^;=][^;]*);')
WORD = re.compile(r'\w')


def lit(t):
    t = t.strip()
    if t.startswith('"'): return t[1:-1]
    if t in ('true', 'false'): return t == 'true'
    return float(t.rstrip('f')) if '.' in t or t.endswith('f') else int(t)


def parse_one(s, i):
    """Parse one statement at s[i:]; return (stmts, next_i)."""
    n = len(s)
    while i < n and s[i].isspace(): i += 1
    if i >= n: return [], n
    if s.startswith('if', i) and not WORD.match(s[i + 2:i + 3] or ' '):
        j = s.index('(', i)
        e = match(s, j, '(', ')')
        cond = compile_expr(s[j + 1:e])
        then, k = parse_one(s, e + 1)
        while k < n and s[k].isspace(): k += 1
        els = []
        if s.startswith('else', k) and not WORD.match(s[k + 4:k + 5] or ' '):
            els, k = parse_one(s, k + 4)
        return [['if', cond, then, els]], k
    if s[i] == '{':
        e = match(s, i, '{', '}')
        return parse_block(s[i + 1:e]), e + 1
    for rx, kind in ((HIDE, 'hide'), (SETV, 'setv'), (LET, 'let')):
        m = rx.match(s, i)
        if m:
            if kind == 'hide': return [['hide', m.group(1), compile_expr(m.group(2))]], m.end()
            if kind == 'setv': return [['setv', m.group(1), lit(m.group(2))]], m.end()
            return [['let', m.group(1), compile_expr(m.group(2))]], m.end()
    # skip any other statement
    d = 0
    j = i
    while j < n:
        c = s[j]
        if c == '"':
            j += 1
            while j < n and s[j] != '"': j += 2 if s[j] == '\\' else 1
        elif c == '(': d += 1
        elif c == ')': d -= 1
        elif c == '{' and d == 0:
            e = match(s, j, '{', '}')
            return [], e + 1
        elif c == ';' and d == 0:
            return [], j + 1
        j += 1
    return [], n


def parse_block(s):
    out, i = [], 0
    while i < len(s):
        st, i2 = parse_one(s, i)
        out += st
        if i2 <= i: i2 = i + 1
        i = i2
    return out


def has_hide(prog):
    return any(st[0] == 'hide' or (st[0] == 'if' and (has_hide(st[2]) or has_hide(st[3]))) for st in prog)


FUNC = re.compile(r'^[ \t]*(?:[\w:<>\*&,\s]+?[\s\*&])?(\w+)::(~?\w+)\s*\(', re.M)


def extract(text):
    """-> {class: [{'func': name, 'ctor': bool, 'prog': [...]}, ...]} for functions that assign hideInEditor."""
    out = {}
    for m in FUNC.finditer(text):
        cls, fn = m.group(1), m.group(2)
        e = match(text, m.end() - 1, '(', ')')
        k = e + 1
        while k < len(text) and text[k] not in '{;':
            k += 1
        if k >= len(text) or text[k] != '{':
            continue
        end = match(text, k, '{', '}')
        body = text[k + 1:end]
        if 'hideInEditor' not in body:
            continue
        prog = parse_block(body)
        if has_hide(prog):
            out.setdefault(cls, []).append({'func': fn, 'ctor': fn == cls, 'prog': prog})
    return out
