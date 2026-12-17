#!/usr/bin/env python3
"""Step 1 of schema generation: parse a BlinderKitten checkout (tag + pinned juce_organicui submodule)
into an intermediate model (model.json): classes, bases, savable parameters, child containers, manager item types.

    extract_model.py CHECKOUT_DIR OUT_model.json

Regex-level C++ parsing, not a compiler. Anything it cannot resolve is recorded under "unresolved" so gaps are visible.
Conventions mirrored from juce_organicui (Controllable::getJSONData, ControllableContainer::getJSONData,
StringUtil::toShortName): a parameter is saved only when changed from its default and not feedback-only/unsavable.
"""
import json, os, re, sys, collections

PARAM_KINDS = {  # addXParameter -> kind
    'Int': 'int', 'Float': 'float', 'Bool': 'bool', 'String': 'string', 'Enum': 'enum', 'Target': 'target',
    'Point2D': 'point2d', 'Point3D': 'point3d', 'Color': 'color', 'File': 'file',
}


def to_short_name(nice):
    """Port of StringUtil::toShortName (ASCII path)."""
    if not nice:
        return ''
    res = nice.replace('/', '_').replace('"', '_')
    for c in "+-()[]{}<>^'@#*$~":
        res = res.replace(c, '#' if c == '#' else '_')
    res = re.sub(r'[^A-Za-z0-9_# ]', '', res)
    out, index = [], 0
    for tok in res.split():
        if index == 0 and tok.upper() == tok:
            tok = tok.lower()
        else:
            tok = (tok[0].lower() if index == 0 else tok[0].upper()) + tok[1:]
        out.append(tok)
        index += 1
    return ''.join(out)


def strip_comments(s):
    s = re.sub(r'/\*.*?\*/', '', s, flags=re.S)
    return re.sub(r'//[^\n]*', '', s)


def split_args(s):
    """Split a call's argument text at top-level commas."""
    args, depth, cur, q = [], 0, [], None
    i = 0
    while i < len(s):
        c = s[i]
        if q:
            cur.append(c)
            if c == '\\':
                i += 1
                cur.append(s[i])
            elif c == q:
                q = None
        elif c in '"\'':
            q = c
            cur.append(c)
        elif c in '([{<' and not (c == '<' and False):
            depth += 1 if c != '<' else 0
            cur.append(c)
        elif c in ')]}':
            depth -= 1
            cur.append(c)
        elif c == ',' and depth == 0:
            args.append(''.join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    if ''.join(cur).strip():
        args.append(''.join(cur).strip())
    return args


def find_call_args(text, start):
    """text[start] is just after '('; return (arg_text, end_index)."""
    depth, i, q = 1, start, None
    while i < len(text):
        c = text[i]
        if q:
            if c == '\\':
                i += 1
            elif c == q:
                q = None
        elif c in '"\'':
            q = c
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return text[start:i], i
        i += 1
    return text[start:], len(text)


def match_brace(text, start):
    """text[start] == '{'; return index of matching '}'."""
    depth, i, q = 0, start, None
    while i < len(text):
        c = text[i]
        if q:
            if c == '\\':
                i += 1
            elif c == q:
                q = None
        elif c in '"\'':
            q = c
        elif c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(text) - 1


def literal(expr):
    """Best-effort literal value of a C++ expression; returns (value, ok)."""
    e = expr.strip()
    e = re.sub(r'^\(\s*(?:float|int|double|bool)\s*\)', '', e).strip()
    m = re.fullmatch(r'\w+(?:\.|->)getProperty\(\s*"[^"]*"\s*,\s*(.+)\)(?:\s*\.to\w+\(\))?', e)
    if m:  # params.getProperty("ID", 1): the constructor default when the factory passes nothing
        return literal(m.group(1))
    m = re.fullmatch(r'"((?:[^"\\]|\\.)*)"', e)
    if m:
        return m.group(1), True
    if e in ('true', 'false'):
        return e == 'true', True
    m = re.fullmatch(r'-?\d+', e)
    if m:
        return int(e), True
    m = re.fullmatch(r'-?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?f?', e)
    if m:
        return float(e.rstrip('f')), True
    return None, False


class Cls:
    def __init__(self, name):
        self.name = name
        self.bases = []
        self.members = {}      # member name -> type string
        self.nice = None       # nice name given to base ctor
        self.member_nice = {}  # member -> nice name from ctor initializer
        self.params = []       # parameter dicts
        self.children = []     # member names added via addChildControllableContainer
        self.type_string = None
        self.item_type = None  # for managers: T in BaseManager<T>
        self.files = set()
        self.itemDataType = None
        self.custom_short = None
        self.flags = {}        # member -> {savable,feedbackOnly}
        self.ui = []           # programs that hide/show parameters in the editor (see ui_visibility.py)
        self.ctor_arg0 = None    # type of the first ctor parameter (a `var params` ctor does not take a nice name)
        self.ctor_defaults = {}  # ctor parameter -> literal default declared in the header

    def to_json(self):
        return {k: (sorted(v) if isinstance(v, set) else v) for k, v in self.__dict__.items()}


def read(path):
    with open(path, encoding='utf-8', errors='replace') as f:
        return strip_comments(f.read())


def collect_files(root, dirs):
    out = []
    for d in dirs:
        for dp, _, fs in os.walk(os.path.join(root, d)):
            if '/ui' in dp.replace('\\', '/').lower().split('juce_organicui')[-1] and 'Source' not in dp:
                continue
            for f in fs:
                if f.endswith(('.h', '.cpp')):
                    out.append(os.path.join(dp, f))
    return sorted(out)


CLASS_RE = re.compile(r'\b(?:class|struct)\s+(?:JUCE_API\s+|ORGANICUI_API\s+)?(\w+)\s*(?:final\s*)?:\s*([^{;]+)\{')


def parse_headers(files, classes):
    for p in files:
        if not p.endswith('.h'):
            continue
        t = read(p)
        for m in CLASS_RE.finditer(t):
            name = m.group(1)
            c = classes.setdefault(name, Cls(name))
            c.files.add(p)
            bases = [b.strip() for b in m.group(2).split(',')]
            for b in bases:
                b = re.sub(r'\b(public|protected|private|virtual)\b', '', b).strip()
                if b:
                    c.bases.append(b)
            end = match_brace(t, m.end() - 1)
            body = t[m.end():end]
            # members at class scope: "Type name;" / "Type* name;" / "Type name = x;"
            for mm in re.finditer(r'(?:(?<=[;{}:])|^)\s*((?:static\s+|const\s+)*[A-Za-z_][\w:]*(?:<[^;(){}]*>)?)\s*(\*?)\s*(\w+)\s*(?:=[^;]*)?;', body):
                typ, star, nm = mm.group(1), mm.group(2), mm.group(3)
                if typ in ('return', 'delete', 'using', 'typedef', 'friend', 'else', 'public', 'private', 'protected'):
                    continue
                c.members.setdefault(nm, typ.replace('const ', '').replace('static ', '').strip())
            for cm in re.finditer(r'(?<![\w:])' + re.escape(name) + r'\s*\(([^;{}]*)\)\s*(?:;|\{|:)', body):
                for ap in split_args(cm.group(1)):
                    am = re.match(r'.*?(\w+)\s*=\s*(.+)$', ap, re.S)
                    if am and literal(am.group(2))[1]:
                        c.ctor_defaults[am.group(1)] = literal(am.group(2))[0]
            gm = re.search(r'getTypeString\(\)\s*const[^{]*\{\s*return\s+([^;]+);', body)
            if gm:
                lit, ok = literal(gm.group(1))
                c.type_string = lit if ok else '$' + gm.group(1).strip()
            dm = re.search(r'DECLARE_TYPE\(\s*"([^"]+)"\s*\)', body)
            if dm:
                c.type_string = dm.group(1)
            # inline default member initialisers: "Type name{...};" ignored
    return classes


def base_manager_item(c):
    for b in c.bases:
        m = re.match(r'(?:BaseManager|Manager)\s*<\s*(\w+)\s*>', b)
        if m:
            return m.group(1)
    return None


def parse_ctors(files, classes):
    ctor_re_tpl = r'\b{n}::{n}\s*\('
    by_file = collections.defaultdict(list)
    for p in files:
        if p.endswith('.cpp'):
            by_file[p] = read(p)
    for p, t in by_file.items():
        for m in re.finditer(r'\b(\w+)::(\1)\s*\(', t):
            name = m.group(1)
            if name not in classes:
                continue
            c = classes[name]
            c.files.add(p)
            args_text, end = find_call_args(t, m.end())
            arg_defaults = dict(c.ctor_defaults)
            am0 = re.match(r'\s*(?:const\s+)?([\w:]+)', args_text)
            c.ctor_arg0 = am0.group(1) if am0 else None
            for ap in split_args(args_text):
                am = re.match(r'.*?(\w+)\s*=\s*(.+)$', ap, re.S)
                if am and literal(am.group(2))[1]:
                    arg_defaults[am.group(1)] = literal(am.group(2))[0]
            j = end + 1
            # initializer list until '{'
            k = t.find('{', j)
            if k < 0:
                continue
            init = t[j:k]
            if ':' in init:
                init = init.split(':', 1)[1]
                # items: name(args)
                pos = 0
                while True:
                    mm = re.compile(r'(\w+)\s*(?:<[^>]*>)?\s*\(').search(init, pos)
                    if not mm:
                        break
                    a, e = find_call_args(init, mm.end())
                    parts = split_args(a)
                    nm = mm.group(1)
                    if parts:
                        lit, ok = literal(parts[0])
                        if not ok and parts[0].strip() in arg_defaults:   # BaseManager(name) with name = "Actions" default
                            lit, ok = arg_defaults[parts[0].strip()], True
                        if ok and isinstance(lit, str):
                            if nm in c.members:
                                c.member_nice[nm] = lit
                            elif nm in ('BaseItem', 'BaseManager', 'EnablingControllableContainer', 'ControllableContainer',
                                        'GenericManager', 'BaseFactory') or nm in classes:
                                c.nice = c.nice or lit
                    pos = e + 1
            b_end = match_brace(t, k)
            body = t[k:b_end + 1]
            parse_body(c, body, classes)
    return classes


ADD_PARAM_RE = re.compile(
    r'(?:(\w+)\s*=\s*)?(?:(\w+)\s*(?:\.|->)\s*)?add(Int|Float|Bool|String|Enum|Target|Point2D|Point3D|Color|File)Parameter\s*\(')


def parse_body(c, body, classes):
    for m in ADD_PARAM_RE.finditer(body):
        var, owner, kind = m.group(1), m.group(2), m.group(3)
        a, _ = find_call_args(body, m.end())
        args = split_args(a)
        if len(args) < 2:
            continue
        name, ok = literal(args[0])
        if not ok:
            c.__dict__.setdefault('unresolved', []).append('param-name:' + args[0])
            continue
        p = {'name': name, 'short': to_short_name(name), 'kind': PARAM_KINDS[kind], 'var': var, 'owner': owner,
             'desc': literal(args[1])[0] if literal(args[1])[1] else None}
        rest = args[2:]
        keys = {'int': ('default', 'min', 'max'), 'float': ('default', 'min', 'max'), 'bool': ('default',),
                'string': ('default',), 'enum': (), 'target': (), 'point2d': ('default_x', 'default_y', 'min_x', 'min_y', 'max_x', 'max_y'),
                'point3d': (), 'color': ('default',), 'file': ('default',)}[p['kind']]
        for kname, expr in zip(keys, rest):
            lit, ok = literal(expr)
            p[kname] = lit if ok else None
            if not ok:
                p[kname + '_expr'] = expr
        c.params.append(p)
    # "var = new XParameter("Name", ...)" (device/target params built by hand, then addParameter)
    NEW_KIND = {'MIDIDeviceParameter': 'string-pair', 'SerialDeviceParameter': 'string', 'NDIDeviceParameter': 'string',
                'NetworkInterfaceParameter': 'string', 'TargetParameter': 'target', 'Point2DParameter': 'point2d',
                'IntParameter': 'int', 'FloatParameter': 'float', 'BoolParameter': 'bool', 'StringParameter': 'string'}
    for m in re.finditer(r'(\w+)\s*=\s*new\s+(\w+Parameter)\s*\(\s*"([^"]+)"', body):
        if m.group(2) in NEW_KIND:
            c.params.append({'name': m.group(3), 'short': to_short_name(m.group(3)), 'kind': NEW_KIND[m.group(2)],
                             'var': m.group(1), 'owner': None, 'desc': None, 'via': 'new'})
    # option lists: "var->addOption(k, v)->addOption(k, v);" (chains) and separate statements
    for st in body.split(';'):
        sm = re.match(r'\s*(\w+)\s*->\s*addOption\s*\(', st)
        if not sm:
            continue
        var = sm.group(1)
        for m in re.finditer(r'addOption\s*\(', st):
            a, _ = find_call_args(st, m.end())
            args = split_args(a)
            label, ok = literal(args[0]) if args else (None, False)
            # EnumParameter::addOption(key, value): the file stores the KEY (first arg); value is runtime data
            data = literal(args[1])[0] if len(args) > 1 and literal(args[1])[1] else None
            for p in c.params:
                if p['var'] == var and p['kind'] == 'enum':
                    opt = {'key': label if ok else None, 'data': data}
                    if len(args) > 1:
                        opt['data_raw'] = args[1].strip()
                    if len(args) > 2 and args[2].strip() == 'false':
                        opt['no_select'] = True    # addOption(key, data, false): does not become the default
                    if not ok:
                        opt['key_expr'] = args[0] if args else None
                    p.setdefault('options', []).append(opt)
    for m in re.finditer(r'(\w+)\s*->\s*(isSavable|isControllableFeedbackOnly|saveValueOnly)\s*=\s*(true|false)\s*;', body):
        c.flags.setdefault(m.group(1), {})[m.group(2)] = (m.group(3) == 'true')
    for m in re.finditer(r'(?:(\w+)\s*(?:\.|->)\s*)?addChildControllableContainer\s*\(\s*(?:&\s*)?(\w+)', body):
        if m.group(1):   # curveContainer.addChildControllableContainer(&curve): the child lives in the owner container
            c.__dict__.setdefault('owned_children', {}).setdefault(m.group(1), []).append(m.group(2))
        else:
            c.children.append(m.group(2))
    for m in re.finditer(r'(\w+)\s*->\s*canBeDisabledByUser\s*=\s*true', body):
        c.flags.setdefault(m.group(1), {})['optional'] = True
    for m in re.finditer(r'(\w+)\s*->\s*(?:setEnabled\s*\(\s*false|enabled\s*=\s*false)', body):
        c.flags.setdefault(m.group(1), {})['disabled'] = True
    m = re.search(r'itemDataType\s*=\s*"([^"]+)"', body)
    if m:
        c.itemDataType = m.group(1)
    m = re.search(r'setCustomShortName\s*\(\s*"([^"]+)"', body)
    if m:
        c.custom_short = m.group(1)
    for m in re.finditer(r'(\w+)\s*(?:\.|->)\s*setNiceName\s*\(\s*"([^"]+)"', body):
        c.member_nice.setdefault(m.group(1), m.group(2))
    for m in re.finditer(r'(\w+)\s*(?:\.|->)\s*(?:setCustomShortName)\s*\(\s*"([^"]+)"', body):
        c.__dict__.setdefault('member_short', {})[m.group(1)] = m.group(2)


def main():
    root, out = sys.argv[1], sys.argv[2]
    dirs = ['Source', 'Modules/juce_organicui']
    files = collect_files(root, dirs)
    classes = {}
    parse_headers(files, classes)
    parse_ctors(files, classes)
    for c in classes.values():
        c.item_type = base_manager_item(c)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ui_visibility
    for p in files:
        if p.endswith('.cpp'):
            for cn, progs in ui_visibility.extract(read(p)).items():
                if cn in classes:
                    classes[cn].ui += progs
    # factory defs: createDef<Cls>("menu", "TypeName"...)
    defs = collections.defaultdict(list)
    for p in files:
        t = read(p)
        for m in re.finditer(r'createDef<\s*(\w+)\s*>\s*\(\s*"([^"]*)"\s*,\s*"([^"]+)"', t):
            defs[p].append({'class': m.group(1), 'menu': m.group(2), 'type': m.group(3)})
        for m in re.finditer(r'createDef\s*\(\s*"([^"]*)"\s*,\s*"([^"]+)"\s*,\s*&\s*(\w+)::create', t):
            defs[p].append({'class': m.group(3), 'menu': m.group(1), 'type': m.group(2)})
    model = {'classes': {n: c.to_json() for n, c in classes.items() if c.params or c.children or c.bases or c.item_type},
             'factory_defs': {os.path.relpath(k, root): v for k, v in defs.items()}}
    for c in model['classes'].values():
        c['files'] = [os.path.relpath(f, root) for f in c['files']]
    # guard: every add*Parameter call in a .cpp should have been captured by some class constructor
    call_rx = re.compile(r'\badd(?:Int|Float|Bool|String|Enum|Target|Point2D|Point3D|Color|File)Parameter\s*\(')
    captured = collections.Counter()
    for c in model['classes'].values():
        for fl in c['files']:
            if fl.endswith('.cpp'):
                captured[fl] += len([p for p in c['params'] if p.get('via') != 'new'])
    unc = {}
    for p in files:
        if p.endswith('.cpp') and '/Source/' in p.replace(root, '/Source/', 1) if False else p.endswith('.cpp'):
            n = len(call_rx.findall(read(p)))
            rel = os.path.relpath(p, root)
            if n > captured.get(rel, 0):
                unc[rel] = n - captured.get(rel, 0)
    model['uncaptured'] = unc
    with open(out, 'w') as f:
        json.dump(model, f, indent=1, sort_keys=True)
    n = len(model['classes'])
    print(f'{n} classes, {sum(len(c["params"]) for c in model["classes"].values())} params')


if __name__ == '__main__':
    main()
