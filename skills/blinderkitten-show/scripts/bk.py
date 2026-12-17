#!/usr/bin/env python3
"""bk.py: schema-driven editor for BlinderKitten show files (.olga). Pinned to the schema in ../references/schema.

Paths address nodes: ROOTKEY/segment/segment...
  plain segment   child container by name        (cues, commands, values ...)
  @name           item of the current manager by niceName   (@"Main cuelist")
  @#12            item whose /id is 12                       (@#2.5 for float ids)
  @[0]            item by index

Commands (every mutating command writes only if lint of the touched file passes; --dry-run shows the diff):
  summary SHOW                          managers, item counts, ids and names
  find SHOW MANAGER [--name S] [--id N] items of a root manager, brief
  get SHOW PATH [--raw]                 node parameters with defaults filled in, children
  tree CLASS [--depth N]                container/item structure under a class, with parameter counts
  schema (CLASS | SHOW PATH) [--json]   compact schema of a class or of the node at PATH
  add SHOW PATH [--name N] [--type T] [--set /addr=value ...]   new item in the manager at PATH
  set SHOW PATH --set /addr=value ...   change parameters (default-valued entries are dropped)
  del SHOW PATH                         delete an item
  lint SHOW                             schema validation (if jsonschema is installed) + duplicate ids
  channeltypes SHOW                     valid /channelType paths in this show (family/channelTypes/type)
  refs SHOW [--to MANAGER]              every id/name reference in the show and what it points at
  renumber SHOW MANAGER OLD NEW         change an item's /id and rewrite every reference to it
  rename SHOW PATH NEWNAME              change niceName and rewrite path references (/shortName) to it
  diff A B                              items added/removed/changed per manager

Values: JSON if it parses (1, 0.5, true, "x", [0,1]) else a plain string. @group:"US-OUT" resolves to that
group's /id (any root manager key works: @cuelist:Main, @preset:Red).
"""
import argparse, collections, copy, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_DIR = os.path.join(HERE, '..', 'references', 'schema')
BASE = 'https://blinderkitten-skills.local/schema/b99/'


class BKError(Exception):
    pass


# ---------------------------------------------------------------- schema access
class Schema:
    def __init__(self, d=SCHEMA_DIR):
        self.d = d
        self.cache = {}

    def file(self, name):
        name = name.replace(BASE, '')
        if name not in self.cache:
            p = os.path.join(self.d, name)
            if not os.path.exists(p):
                raise BKError(f'unknown schema file {name}')
            with open(p, encoding='utf-8') as fh:
                self.cache[name] = json.load(fh)
        return self.cache[name]

    def root(self):
        return self.file('root.schema.json')

    def resolve(self, node):
        """Follow a {'$ref'} wrapper."""
        while isinstance(node, dict) and '$ref' in node:
            node = self.file(node['$ref'])
        return node

    def concrete(self, node, instance):
        """Resolve polymorphic wrappers (allOf of if type==X then $ref) using instance['type']."""
        node = self.resolve(node)
        if 'properties' in node and 'allOf' in node and 'parameters' not in node['properties']:
            t = instance.get('type') if isinstance(instance, dict) else None
            for br in node['allOf']:
                if br['if']['properties']['type']['const'] == t:
                    return self.resolve(br['then'])
            raise BKError(f'{node.get("title")}: unknown type {t!r}; one of {node["properties"]["type"]["enum"]}')
        return node

    def children(self, node):
        c = node['properties'].get('containers', {})
        return {k: v for k, v in c.get('properties', {}).items()}

    def item_ref(self, node):
        it = node['properties'].get('items')
        return it['items'] if it and it.get('items') else None

    def params(self, node):
        """addr -> value schema (with default, enum, ...)"""
        pa = node['properties'].get('parameters', {}).get('items', {})
        out = {}
        for br in pa.get('allOf', []):
            addr = br['if']['properties']['controlAddress']['const']
            out[addr] = br['then']['properties']['value']
        return out

    def known_addrs(self, node):
        pa = node['properties'].get('parameters', {}).get('items', {})
        return pa.get('properties', {}).get('controlAddress', {}).get('enum')


# ---------------------------------------------------------------- show file
class Show:
    def __init__(self, path):
        self.path = path
        self.mtime = os.stat(path).st_mtime_ns
        with open(path, encoding='utf-8') as fh:
            self.raw = fh.read()
        self.data = json.loads(self.raw)

    def save(self, force=False):
        # BlinderKitten only touches the file on an explicit save in the app, not just by being
        # open; this mtime check is what actually catches that (not a process-running check).
        if os.stat(self.path).st_mtime_ns != self.mtime and not force:
            raise BKError(f'{self.path} changed on disk since it was read; reload (Olga may have saved). --force to override')
        shutil.copy2(self.path, self.path + '.bak')
        text = json.dumps(self.data)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(self.path)), suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        os.chmod(tmp, os.stat(self.path).st_mode & 0o7777)   # keep the original permissions (mkstemp creates 0600)
        os.replace(tmp, self.path)


def param_get(node, addr):
    for p in node.get('parameters', []):
        if p.get('controlAddress') == addr:
            return p
    return None


def param_set(node, addr, value, spec):
    """Write value; drop the entry when equal to the schema default."""
    node.setdefault('parameters', [])
    cur = param_get(node, addr)
    d = spec.get('default')
    same = value == d and (isinstance(value, bool) == isinstance(d, bool))
    if 'default' in spec and same and not spec.get('x-optional'):
        if cur is not None:
            node['parameters'].remove(cur)
        if not node['parameters']:
            del node['parameters']
        return
    if cur is None:
        cur = {'value': value, 'controlAddress': addr}
        node['parameters'].append(cur)
    else:
        cur['value'] = value
    if spec.get('x-optional'):
        cur['enabled'] = True   # parameters with an enable toggle are ignored unless "enabled" is true (some start disabled)


def effective(node, spec_map):
    vals = {}
    for addr, spec in spec_map.items():
        p = param_get(node, addr)
        if p is not None and 'value' in p:
            vals[addr] = (p['value'], False)
        elif 'default' in spec:
            vals[addr] = (spec['default'], True)
    return vals


def name_matches(item, name):
    """niceName ("3 - Master") or the plain /name parameter ("Master") both address an item."""
    if item.get('niceName') == name:
        return True
    p = param_get(item, '/name')
    return bool(p and p.get('value') == name)


def item_id(item, sch=None, iref=None):
    """/id of an item. Omitted /id means its default (1), but only for classes that have an /id parameter."""
    p = param_get(item, '/id')
    if p and 'value' in p:
        return p['value']
    if sch is None:
        return None
    try:
        specs = sch.params(sch.concrete(iref, item))
    except BKError:
        return None
    return specs['/id'].get('default') if '/id' in specs else None


# ---------------------------------------------------------------- navigation
def parse_selector(seg):
    s = seg[1:]
    if s.startswith('#'):
        return ('id', float(s[1:]) if '.' in s else int(s[1:]))
    m = re.fullmatch(r'\[(\d+)\]', s)
    if m:
        return ('index', int(m.group(1)))
    return ('name', s.strip('"'))


def select_item(items, sel, where, idf=item_id):
    kind, v = sel
    if kind == 'index':
        if v >= len(items):
            raise BKError(f'{where}: index {v} out of range (0..{len(items) - 1})')
        return items[v]
    hits = [i for i in items if (name_matches(i, v) if kind == 'name' else idf(i) == v)]
    if not hits:
        have = [i.get('niceName') for i in items][:15]
        raise BKError(f'{where}: no item with {kind} {v!r}; have {have}')
    if len(hits) > 1:
        raise BKError(f'{where}: {len(hits)} items match {kind} {v!r}; use @[index]')
    return hits[0]


def walk(show, sch, path, write=False):
    """-> (instance node, schema node, parent items list or None, parent manager node)."""
    segs = [s for s in path.split('/') if s]
    if not segs:
        raise BKError('empty path')
    root_key = segs[0]
    rprops = sch.root()['properties']
    if root_key not in rprops:
        raise BKError(f'unknown root key {root_key!r}; known: {sorted(rprops)}')
    inst = show.data.setdefault(root_key, {})
    snode = sch.resolve(rprops[root_key])
    parent_list, parent_mgr = None, None
    where = root_key
    for seg in segs[1:]:
        if seg.startswith('@'):
            iref = sch.item_ref(snode)
            if iref is None:
                raise BKError(f'{where}: not a manager (no items)')
            items = inst.get('items', [])
            item = select_item(items, parse_selector(seg), where, lambda i, r=iref: item_id(i, sch, r))
            parent_list, parent_mgr = items, inst
            inst, snode = item, sch.concrete(iref, item)
        else:
            ch = sch.children(snode)
            if seg not in ch:
                raise BKError(f'{where}: no container {seg!r}; has {sorted(ch)}')
            if write and 'x-ui' in snode:
                hid, _ = ui_state(snode, inst, sch.params(snode))
                if hid.get('/@' + seg) is True:
                    raise BKError(f'{where}/{seg}: this container is hidden in the BlinderKitten UI for the item\'s current settings, so the user could not see or correct what is written there; change the setting that reveals it first (see the reference)')
            inst = inst.setdefault('containers', {}).setdefault(seg, {})
            snode = sch.resolve(ch[seg])
            parent_list = None
        where += '/' + seg
    return inst, snode, parent_list, parent_mgr


# ---------------------------------------------------------------- value coercion / validation
def parse_value(s):
    try:
        return json.loads(s)
    except ValueError:
        return s


def resolve_refs(show, v, spec=None, sch=None):
    if isinstance(v, str):
        m = re.fullmatch(r'@(\w+):(.+)', v)
        if m:
            mgr, name = m.group(1), m.group(2).strip('"')
            items = show.data.get(mgr, {}).get('items', [])
            hits = [i for i in items if name_matches(i, name)]
            if len(hits) != 1:
                raise BKError(f'@{mgr}:{name}: {len(hits)} matches in {mgr} (have {[i.get("niceName") for i in items][:12]})')
            if spec and spec.get('x-ref', {}).get('by') == 'shortName':
                return '/' + to_short_name(name)
            iref = root_items(show.data, sch, mgr)[0] if sch else None
            i = item_id(hits[0], sch, iref)
            if i is None:
                raise BKError(f'@{mgr}:{name}: item has no /id (path-referenced items use the target parameter form /shortName)')
            return i
    return v


def check_value(addr, v, spec):
    t = spec.get('type')
    ok = {'integer': lambda x: isinstance(x, int) and not isinstance(x, bool),
          'number': lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
          'boolean': lambda x: isinstance(x, bool), 'string': lambda x: isinstance(x, str),
          'array': lambda x: isinstance(x, list)}.get(t, lambda x: True)
    if not ok(v):
        raise BKError(f'{addr}: expected {t}, got {v!r}' + (f' (default {spec["default"]!r})' if 'default' in spec else ''))
    if 'enum' in spec and v not in spec['enum']:
        raise BKError(f'{addr}: {v!r} not allowed; one of {spec["enum"]}')
    if 'minimum' in spec and v < spec['minimum']:
        raise BKError(f'{addr}: {v} below minimum {spec["minimum"]}')
    if 'maximum' in spec and v > spec['maximum']:
        raise BKError(f'{addr}: {v} above maximum {spec["maximum"]}')
    return float(v) if t == 'number' and isinstance(v, int) else v


# ---------------------------------------------------------------- UI visibility
# The app hides some parameters (hideInEditor) always or depending on other parameters. A value written to a parameter the user
# cannot see is a side effect they cannot find or fix, so mutations refuse it and lint reports it. The schema carries the app's own
# show/hide logic as a small program (x-ui); see maintainers/ui_visibility.py for its grammar.
def _tv(x):
    return None if x is None else bool(x)


def ui_state(snode, inst, specs):
    """-> (hidden, resets): hidden maps addr -> True/False/None(unknown); resets = [(addr, value)] the app would apply."""
    ui = snode.get('x-ui')
    if not ui:
        return {}, []
    enums = ui.get('enums', {})
    vals = {}
    for addr, spec in specs.items():
        p = param_get(inst, addr)
        if p is not None and 'value' in p:
            vals[addr] = p['value']
        elif 'default' in spec:
            vals[addr] = spec['default']
    env = {}
    consts = {d['id'] for m in enums.values() for d in m.values() if isinstance(d, dict)}

    def conv(short, key):
        d = enums.get(short, {}).get(key, key)
        return ('ID', d['id']) if isinstance(d, dict) else d

    def ev(n):
        k = n[0]
        if k == 'lit': return n[1]
        if k == 'id':
            return env[n[1]] if n[1] in env else ('ID', n[1]) if n[1] in consts else None   # unknown identifier: unknown
        if k == 'unk': return None
        if k == 'p':
            raw = vals.get('/' + n[1])
            if raw is None: return None
            if n[1] in enums and n[2] != 'key': return conv(n[1], raw)
            return bool(raw) if n[2] == 'bool' else raw
        if k == 'not':
            a = _tv(ev(n[1]))
            return None if a is None else not a
        if k in ('and', 'or'):
            a, b = _tv(ev(n[1])), _tv(ev(n[2]))
            if k == 'and': return False if (a is False or b is False) else None if (a is None or b is None) else True
            return True if (a is True or b is True) else None if (a is None or b is None) else False
        if k in ('eq', 'ne'):
            a, b = ev(n[1]), ev(n[2])
            if a is None or b is None: return None
            if isinstance(a, tuple) != isinstance(b, tuple): return None      # unresolved identifier vs value: unknown
            num = isinstance(a, (int, float)) and isinstance(b, (int, float))
            same = (a == b) if (num or isinstance(a, tuple)) else str(a) == str(b)
            return same if k == 'eq' else not same
        return None

    hid, resets = {}, []

    def run(prog, h, v, certain, top, ctor):
        for st in prog:
            k = st[0]
            if k == 'let':
                env[st[1]] = ev(st[2])
            elif k == 'hide':
                r = ev(st[2])
                weak = top and not ctor and st[2][0] == 'lit'    # unconditional hide in a helper function: when it runs is unknown
                h['/' + st[1]] = bool(r) if (r is not None and certain and not weak) else None
            elif k == 'setv':
                if certain:
                    resets.append(('/' + st[1], st[2]))
            elif k == 'if':
                c = _tv(ev(st[1]))
                if c is True: run(st[2], h, v, certain, False, ctor)
                elif c is False: run(st[3], h, v, certain, False, ctor)
                else:
                    ha, hb = dict(h), dict(h)
                    run(st[2], ha, v, False, False, ctor); run(st[3], hb, v, False, False, ctor)
                    for key in set(ha) | set(hb):
                        h[key] = ha.get(key) if ha.get(key) == hb.get(key) else None

    for f in ui['programs']:
        run(f['prog'], hid, vals, True, True, f['ctor'])
    return hid, resets


def ui_hidden_conflicts(snode, inst, specs, addrs=None):
    """Parameters that are definitely hidden in the UI right now yet carry a non-default value."""
    hid, _ = ui_state(snode, inst, specs)
    out = []
    for p in inst.get('parameters', []):
        a = p.get('controlAddress')
        spec = specs.get(a)
        if spec is None or hid.get(a) is not True or (addrs is not None and a not in addrs):
            continue
        d = spec.get('default')    # no default: "empty" (None, "", [])
        if p.get('value') != d and not ('default' not in spec and p.get('value') in (None, '', [])):
            out.append((a, p.get('value'), d))
    return out


def ui_problems(data, sch):
    out = []
    for where, inst, snode in walk_nodes(data, sch):
        if 'x-ui' not in snode:
            continue
        for a, v, d in ui_hidden_conflicts(snode, inst, sch.params(snode)):
            if d is None or isinstance(d, str):
                continue   # no default (ranges, view state) or an enum/string selector: the app itself saves these while hidden,
                           # and a hidden selector for an inactive branch changes nothing. Numbers and booleans are the harmful case.
            out.append(f'{where}{a}: {v!r} (default {d!r}) but this parameter is hidden in the BlinderKitten UI for the item\'s current settings: the user cannot see or correct it')
    return out


def apply_sets(show, sch, inst, snode, sets):
    specs = sch.params(snode)
    touched = []
    for s in sets or []:
        if '=' not in s:
            raise BKError(f'--set expects /addr=value, got {s!r}')
        addr, raw = s.split('=', 1)
        if addr not in specs:
            raise BKError(f'{snode.get("title")}: unknown parameter {addr!r}; known: {sorted(specs)}')
        v = check_value(addr, resolve_refs(show, parse_value(raw), specs[addr], sch), specs[addr])
        param_set(inst, addr, v, specs[addr])
        touched.append(addr)
    if touched and 'x-ui' in snode:
        bad = ui_hidden_conflicts(snode, inst, specs, set(touched))
        if bad:
            a, v, d = bad[0]
            raise BKError(f'{a}={v!r}: this parameter is hidden in the BlinderKitten UI for these settings, so the user could not see or correct it. '
                          f'Do not set it (default {d!r}); see `schema <Class>` and the reference for what makes it visible')
        hid, resets = ui_state(snode, inst, specs)
        for a, val in resets:    # what the app does itself when it hides a parameter
            if hid.get(a) is True and a in specs and param_get(inst, a) is not None:
                param_set(inst, a, val, specs[a])


# ---------------------------------------------------------------- commands
def cmd_summary(a, sch):
    show = Show(a.show)
    for k, v in show.data.items():
        if isinstance(v, dict) and 'items' in v:
            items = v['items']
            print(f'{k}: {len(items)} items')
            iref = sch.item_ref(sch.resolve(sch.root()['properties'][k])) if k in sch.root()['properties'] else None
            for i in items[:a.limit]:
                print(f'  id={item_id(i, sch, iref) if iref else None} {i.get("niceName")!r} type={i.get("type")}')
            if len(items) > a.limit:
                print(f'  ... {len(items) - a.limit} more')
        else:
            print(f'{k}: container')


def cmd_find(a, sch):
    show = Show(a.show)
    inst, snode, _, _ = walk(show, sch, a.manager)

    if a.recursive:
        name_l = a.name.lower() if a.name else None
        id_v = parse_value(a.id) if a.id is not None else None
        for where, it, _ in walk_from(inst, snode, a.manager, sch):
            if it is inst or 'niceName' not in it:
                continue   # the starting node itself, and plain containers (managers), are not matches
            if name_l and name_l not in str(it.get('niceName')).lower():
                continue
            # id is matched on the item's own explicit /id only (no default/x-ref resolution,
            # since the enclosing manager isn't tracked through a recursive walk); good enough
            # for a quick lookup, use `get` on the printed path for the fully-resolved id.
            i = item_id(it)
            if id_v is not None and i != id_v:
                continue
            print(f'{where}  id={i} {it.get("niceName")!r}')
        return

    iref = sch.item_ref(snode)
    if iref is None:
        raise BKError(f'{a.manager}: not a manager (no items); use --recursive to search its subtree')
    item_id_ = lambda i: item_id(i, sch, iref)
    for n, i in enumerate(inst.get('items', [])):
        if a.name and a.name.lower() not in str(i.get('niceName')).lower():
            continue
        if a.id is not None and item_id_(i) != parse_value(a.id):
            continue
        print(f'{a.manager}/@[{n}]  id={item_id_(i)} {i.get("niceName")!r}')


def cmd_get(a, sch):
    show = Show(a.show)
    inst, snode, _, _ = walk(show, sch, a.path)
    if a.raw:
        print(json.dumps(inst, indent=1))
        return
    print(f'# {snode.get("title")}  niceName={inst.get("niceName")!r} type={inst.get("type")}')
    for addr, (v, dflt) in sorted(effective(inst, sch.params(snode)).items()):
        print(f'{addr} = {json.dumps(v)}' + ('   (default)' if dflt else ''))
    ch = sch.children(snode)
    if ch:
        print('containers:', ', '.join(sorted(ch)))
    if sch.item_ref(snode) is not None:
        print(f'items: {len(inst.get("items", []))}')


def table(sch, snode, inst=None):
    lines = [f'# {snode.get("title")}' + (f'  type="{snode["x-type"]}"' if snode.get('x-type') else '')]
    hid, _ = ui_state(snode, inst or {}, {} if inst is None else sch.params(snode))   # class view: no values, only unconditional hides are certain
    for addr, spec in sorted(sch.params(snode).items()):
        bits = [spec.get('type', '?')]
        if hid.get(addr) is True:
            bits.append('HIDDEN IN UI' + (' (never shown; do not write)' if inst is None else ' for this item (do not write)'))
        elif addr in hid:
            bits.append('UI: shown only for some settings of other parameters (see UI_HIDDEN.txt; `schema SHOW PATH` evaluates it for an item)')
        if 'enum' in spec:
            bits.append('one of ' + json.dumps(spec['enum']))
        if 'default' in spec:
            bits.append(f'default {json.dumps(spec["default"])}')
        if spec.get('x-optional'):
            bits.append('has enable toggle (bk.py writes "enabled": true when you set it; starts ' + ('enabled' if spec.get('x-default-enabled', True) else 'DISABLED') + ')')
        if 'minimum' in spec or 'maximum' in spec:
            bits.append(f'range [{spec.get("minimum", "")}..{spec.get("maximum", "")}]')
        lines.append(f'  {addr}: ' + ', '.join(bits) + (f'  -- {spec["description"]}' if spec.get('description') else ''))
    for k, v in sorted(sch.children(snode).items()):
        lines.append(f'  container {k} -> {v["$ref"].replace(".schema.json", "")}')
    iref = sch.item_ref(snode)
    if iref:
        lines.append(f'  items -> {iref["$ref"].replace(".schema.json", "")}')
    return '\n'.join(lines)


def cmd_schema(a, sch):
    if a.show_or_class.endswith(('.olga', '.json')) and a.path:
        show = Show(a.show_or_class)
        inst, snode, _, _ = walk(show, sch, a.path)
    else:
        inst = None
        name = a.show_or_class if a.show_or_class.endswith('.schema.json') else a.show_or_class + '.schema.json'
        snode = sch.resolve({'$ref': name})
        if 'allOf' in snode and 'parameters' not in snode['properties']:
            by = collections.defaultdict(list)
            for br in snode['allOf']:
                by[br['then']['$ref'].replace('.schema.json', '')].append(br['if']['properties']['type']['const'])
            print(f'# {snode["title"]}: {len(snode["allOf"])} types; use `schema <Class>` for parameters')
            for cls, types in sorted(by.items()):
                print(f'  {cls}: ' + ', '.join(f'"{t}"' for t in types))
            return
    print(json.dumps(snode, indent=1) if a.json else table(sch, snode, inst))


def cmd_tree(a, sch):
    seen = set()

    def rec(ref, key, depth, indent):
        node = sch.resolve(ref)
        if 'allOf' in node and 'parameters' not in node['properties']:
            print(f'{indent}{key}: {node["title"]}')
            return
        n = len(sch.params(node))
        tag = f' [{n} params]' if n else ''
        print(f'{indent}{key} {node.get("title")}{tag}' + ('  type="%s"' % node['x-type'] if node.get('x-type') else ''))
        if depth == 0 or node['$id'] in seen:
            if node['$id'] in seen:
                print(f'{indent}  (seen above)')
            return
        seen.add(node['$id'])
        for k, v in sorted(sch.children(node).items()):
            rec(v, k + ':', depth - 1, indent + '  ')
        it = sch.item_ref(node)
        if it:
            rec(it, 'items:', depth - 1, indent + '  ')

    rec({'$ref': a.name if a.name.endswith('.schema.json') else a.name + '.schema.json'}, '', a.depth, '')


def new_item(sch, iref, name, typ, sets, show, inst_mgr):
    probe = {'type': typ} if typ else {}
    ref = sch.resolve(iref)
    if 'allOf' in ref and 'parameters' not in ref['properties'] and not typ:
        raise BKError(f'{ref["title"]}: --type required, one of {ref["properties"]["type"]["enum"]}')
    snode = sch.concrete(iref, probe)
    item = {}
    if name:
        item['niceName'] = name
    xt = typ or snode.get('x-type')   # polymorphic managers (interfaces, actions): the requested type string is what is stored
    if xt:
        item['type'] = xt
    apply_sets(show, sch, item, snode, sets)
    specs = sch.params(snode)
    if '/id' in specs and not any(s.startswith('/id=') for s in (sets or [])):
        ids = [item_id(i, sch, iref) for i in inst_mgr.get('items', [])]
        ids = [i for i in ids if i is not None]
        nxt = (max(ids) + 1) if ids else 1
        if specs['/id'].get('type') == 'number':
            nxt = float(nxt)
        param_set(item, '/id', nxt, specs['/id'])
    if name and '/name' in specs and '/id' in specs:
        # convention of Cuelist/Preset/Group/Fixture...: /name holds the plain name, niceName is "<id> - <name>"
        param_set(item, '/name', name, specs['/name'])
        item['niceName'] = f'{int(item_id(item, sch, iref)) if float(item_id(item, sch, iref)).is_integer() else item_id(item, sch, iref)} - {name}'
    return item


def add_item(show, sch, path, name=None, typ=None, sets=()):
    """Library entry point: append a new item to the manager at PATH and return it (nothing is written to disk)."""
    inst, snode, _, _ = walk(show, sch, path, write=True)
    iref = sch.item_ref(snode)
    if iref is None:
        raise BKError(f'{path} is not a manager (no items)')
    item = new_item(sch, iref, name, typ, list(sets), show, inst)
    inst.setdefault('items', []).append(item)
    return item


def cmd_add(a, sch):
    show = Show(a.show)
    item = add_item(show, sch, a.path, a.name, a.type, a.set)
    finish(a, show, sch, f'added {item.get("niceName")!r} to {a.path}')


def cmd_set(a, sch):
    show = Show(a.show)
    inst, snode, _, _ = walk(show, sch, a.path, write=True)
    apply_sets(show, sch, inst, snode, a.set)
    finish(a, show, sch, f'set {len(a.set)} parameter(s) on {a.path}')


def cmd_del(a, sch):
    show = Show(a.show)
    inst, _, plist, _ = walk(show, sch, a.path, write=True)
    if plist is None:
        raise BKError('del needs an item path ending in @selector')
    plist.remove(inst)
    finish(a, show, sch, f'deleted {a.path} (references to its id are NOT rewritten)')


def duplicates(data, sch):
    """Duplicate /id within any manager, at any depth (only for item classes that have /id)."""
    out = []

    def rec(inst, snode, where):
        iref = sch.item_ref(snode)
        if iref is not None and inst.get('items'):
            ids = collections.Counter()
            for n, it in enumerate(inst['items']):
                try:
                    cs = sch.concrete(iref, it)
                except BKError:
                    continue
                i = item_id(it, sch, iref)
                if i is not None:
                    ids[i] += 1
                for k, ch in sch.children(cs).items():
                    if k in it.get('containers', {}):
                        rec(it['containers'][k], sch.resolve(ch), f'{where}/@[{n}]/{k}')
            out.extend(f'{where}: id {i} used {n} times' for i, n in ids.items() if n > 1)
        for k, ch in sch.children(snode).items():
            if k in inst.get('containers', {}):
                rec(inst['containers'][k], sch.resolve(ch), f'{where}/{k}')

    for k, v in data.items():
        if k in sch.root()['properties'] and isinstance(v, dict) and '$ref' in sch.root()['properties'][k]:
            rec(v, sch.resolve(sch.root()['properties'][k]), k)
    return out


def to_short_name(nice):
    """Port of juce_organicui StringUtil::toShortName (ASCII path); item references by path use it."""
    res = nice.replace('/', '_').replace('"', '_')
    for c in "+-()[]{}<>^'@#*$~":
        res = res.replace(c, '_')
    res = re.sub(r'[^A-Za-z0-9_# ]', '', res)
    out = []
    for i, tok in enumerate(res.split()):
        tok = tok.lower() if i == 0 and tok.upper() == tok else (tok[0].lower() if i == 0 else tok[0].upper()) + tok[1:]
        out.append(tok)
    return ''.join(out)


def walk_from(inst, snode, where, sch):
    """Yield (where, instance, schema node) for INST/SNODE and everything nested under it
    (sub-containers and, recursively, items of any manager found along the way)."""
    yield where, inst, snode
    for k, ch in sch.children(snode).items():
        if k in inst.get('containers', {}):
            yield from walk_from(inst['containers'][k], sch.resolve(ch), f'{where}/{k}', sch)
    iref = sch.item_ref(snode)
    if iref is not None:
        for n, it in enumerate(inst.get('items', [])):
            try:
                cs = sch.concrete(iref, it)
            except BKError:
                continue
            yield from walk_from(it, cs, f'{where}/@[{n}]', sch)


def walk_nodes(data, sch):
    """Yield (where, instance, schema node) for every container and item in the show."""
    for k, ref in sch.root()['properties'].items():
        if '$ref' in ref and isinstance(data.get(k), dict):
            yield from walk_from(data[k], sch.resolve(ref), k, sch)
    ps = sch.root()['properties'].get('projectSettings', {}).get('properties', {}).get('containers', {}).get('properties', {})
    for k, ref in ps.items():
        c = data.get('projectSettings', {}).get('containers', {}).get(k)
        if isinstance(c, dict):
            yield from walk_from(c, sch.resolve(ref), f'projectSettings/{k}', sch)


def iter_refs(data, sch):
    """Yield dicts for every reference parameter: where, inst, addr, spec, to (root manager), by, value, explicit."""
    for where, inst, snode in walk_nodes(data, sch):
        specs = sch.params(snode)
        for addr, spec in specs.items():
            x = spec.get('x-ref')
            if not x:
                continue
            if 'switch' in x:
                dp = param_get(inst, x['switch'])
                to = x['map'].get(dp.get('value')) if dp else None
            else:
                to = x['to']
            if to is None:
                continue
            p = param_get(inst, addr)
            explicit = bool(p and 'value' in p)
            value = p['value'] if explicit else spec.get('default')
            yield {'where': where, 'inst': inst, 'addr': addr, 'spec': spec, 'to': to, 'by': x['by'],
                   'value': value, 'explicit': explicit, 'node': snode}


def root_items(data, sch, key):
    ref = sch.root()['properties'].get(key)
    if not ref:
        return None, []
    snode = sch.resolve(ref)
    iref = sch.item_ref(snode)
    return iref, data.get(key, {}).get('items', [])


def dangling(data, sch):
    out, cache = [], {}
    for r in iter_refs(data, sch):
        to, v = r['to'], r['value']
        if to not in cache:
            iref, items = root_items(data, sch, to)
            cache[to] = ({item_id(i, sch, iref) for i in items}, {to_short_name(str(i.get('niceName', ''))).lower() for i in items})
        ids, shorts = cache[to]
        if r['by'] == 'id':
            if isinstance(v, (int, float)) and v > 0 and v not in ids:
                out.append(f'{r["where"]} {r["addr"]}={v}: no {to} with id {v}')
        elif isinstance(v, str) and v.strip('/'):
            first = v.strip('/').split('/')[0]
            if first.lower() not in shorts:
                out.append(f'{r["where"]} {r["addr"]}={v!r}: no {to} item named "{first}" (paths use the short name of niceName)')
    return out


def channel_type_paths(data):
    """{'/color/channelTypes/red': 'Red', ...} for the families defined in the show (paths use short names)."""
    out = {}
    for fam in data.get('channelFamilies', {}).get('items', []):
        fs = to_short_name(fam.get('niceName', ''))
        for ct in fam.get('containers', {}).get('channelTypes', {}).get('items', []):
            out[f'/{fs}/channelTypes/{to_short_name(ct.get("niceName", ""))}'] = ct.get('niceName')
    return out


def bad_channel_types(data, sch):
    """/channelType values that name no channel type of this show (skipped when the show defines no families)."""
    paths = channel_type_paths(data)
    lower = {k.lower() for k in paths}      # case-insensitive: older saves spell short names differently (pTSpeed vs ptSpeed)
    if not paths:
        return []
    out = []
    for where, inst, snode in walk_nodes(data, sch):
        p = param_get(inst, '/channelType')
        if p and isinstance(p.get('value'), str) and p['value'] and p['value'].lower() not in lower:
            out.append(f'{where} /channelType={p["value"]!r}: no such channel type in this show (see `bk.py channeltypes`)')
    return out


def cmd_channeltypes(a, sch):
    for path, name in channel_type_paths(Show(a.show).data).items():
        print(f'{path}\t{name}')


def schema_errors(data, sch):
    try:
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
    except ImportError:
        return None
    reg = Registry()
    for f in os.listdir(sch.d):
        if f.endswith('.schema.json'):
            s = sch.file(f)
            reg = reg.with_resource(s['$id'], Resource.from_contents(s))
    v = Draft202012Validator(sch.root(), registry=reg)
    errs = []
    for e in v.iter_errors(data):
        path = '/'.join(str(x) for x in e.absolute_path)
        errs.append(f'{path}: {e.message[:200]}')
    return errs


_warned_missing_jsonschema = False


def lint(data, sch):
    problems = duplicates(data, sch) + dangling(data, sch) + bad_channel_types(data, sch) + ui_problems(data, sch)
    se = schema_errors(data, sch)
    if se is None:
        global _warned_missing_jsonschema
        if not _warned_missing_jsonschema:
            print('note: jsonschema not installed, full schema validation skipped for this whole run (pip install jsonschema)', file=sys.stderr)
            _warned_missing_jsonschema = True
    else:
        problems += se
    return problems


def cmd_lint(a, sch):
    show = Show(a.show)
    probs = lint(show.data, sch)
    for p in probs[:a.limit]:
        print(p)
    print(f'{len(probs)} problem(s)')
    return 1 if probs else 0


def save_checked(show, sch, baseline=(), force=False):
    """Library entry point: lint, refuse if it adds problems relative to `baseline` (lint(...) taken before editing), then save."""
    probs = [p for p in lint(show.data, sch) if p not in set(baseline)]
    if probs:
        raise BKError(f'{len(probs)} new problem(s), file not written: {probs[:5]}')
    show.save(force=force)


def finish(a, show, sch, msg):
    before = set(lint_cache.get(a.show, []))
    probs = [p for p in lint(show.data, sch) if p not in before]
    if probs:
        for p in probs[:20]:
            print('REFUSED:', p, file=sys.stderr)
        raise BKError(f'{len(probs)} new problem(s); file not written')
    if a.dry_run:
        print('dry run:', msg)
        return
    show.save(force=a.force)
    print(msg)


lint_cache = {}


def summarize_items(v):
    return {(item_id(i), i.get('niceName'), n): i for n, i in enumerate(v.get('items', []))}


def cmd_renumber(a, sch):
    show = Show(a.show)
    iref, items = root_items(show.data, sch, a.manager)
    if iref is None:
        raise BKError(f'{a.manager!r} is not a root manager; roots: {[k for k, v in sch.root()["properties"].items() if "$ref" in v]}')
    old, new = parse_value(a.old), parse_value(a.new)
    ids = {item_id(i, sch, iref): i for i in items}
    if old not in ids:
        raise BKError(f'{a.manager}: no item with id {old}')
    if new in ids:
        raise BKError(f'{a.manager}: id {new} already used by {ids[new].get("niceName")!r}')
    specs = sch.params(sch.concrete(iref, ids[old]))
    if '/id' not in specs:
        raise BKError(f'{a.manager} items have no /id')
    num = lambda v: float(v) if specs['/id'].get('type') == 'number' else v
    changed = 0
    for r in list(iter_refs(show.data, sch)):
        if r['to'] == a.manager and r['by'] == 'id' and r['value'] == old and r['inst'] is not ids[old]:
            param_set(r['inst'], r['addr'], num(new) if r['spec'].get('type') == specs['/id'].get('type') else new, r['spec'])
            changed += 1
    param_set(ids[old], '/id', num(new), specs['/id'])
    # ranges (from..to) that span the old id silently change meaning
    pairs = [('/id', '/lastID'), ('/idFrom', '/idTo'), ('/targetID', '/targetIDTo'), ('/fixtureIDFrom', '/fixtureIDTo')]
    for where, inst, snode in walk_nodes(show.data, sch):
        for lo, hi in pairs:
            pl, ph = param_get(inst, lo), param_get(inst, hi)
            if pl and ph and isinstance(pl.get('value'), (int, float)) and isinstance(ph.get('value'), (int, float)) \
                    and pl['value'] < old < ph['value']:
                print(f'WARN {where}: range {lo}..{hi} = {pl["value"]}..{ph["value"]} spans old id {old}', file=sys.stderr)
    finish(a, show, sch, f'{a.manager}: id {old} -> {new}, {changed} reference(s) rewritten')


def cmd_rename(a, sch):
    show = Show(a.show)
    inst, snode, _, _ = walk(show, sch, a.path)
    root_key = a.path.split('/')[0]
    old_name = inst.get('niceName', '')
    old_short, new_short = to_short_name(old_name), to_short_name(a.newname)
    changed = 0
    if old_short != new_short:
        for r in list(iter_refs(show.data, sch)):
            v = r['value']
            if r['to'] == root_key and r['by'] == 'shortName' and r['explicit'] and isinstance(v, str):
                parts = v.split('/')
                if len(parts) > 1 and parts[1] == old_short:
                    parts[1] = new_short
                    param_set(r['inst'], r['addr'], '/'.join(parts), r['spec'])
                    changed += 1
    inst['niceName'] = a.newname
    specs = sch.params(snode)
    if '/name' in specs and '/id' in specs:
        param_set(inst, '/name', a.newname, specs['/name'])
        i = item_id(inst, sch, {'$ref': snode['$id'].replace(BASE, '')})
        inst['niceName'] = f'{i} - {a.newname}'
    finish(a, show, sch, f'renamed {old_name!r} -> {a.newname!r}, {changed} path reference(s) rewritten (short name {old_short} -> {new_short})')


def cmd_refs(a, sch):
    show = Show(a.show)
    for r in iter_refs(show.data, sch):
        if a.to is None or r['to'] == a.to:
            print(f'{r["where"]} {r["addr"]} -> {r["to"]} by {r["by"]} = {r["value"]!r}' + ('' if r['explicit'] else ' (default)'))


def cmd_diff(a, sch):
    A, B = Show(a.a).data, Show(a.b).data
    for k in sorted(set(A) | set(B)):
        va, vb = A.get(k), B.get(k)
        if va == vb:
            continue
        if isinstance(va, dict) and isinstance(vb, dict) and ('items' in va or 'items' in vb):
            ia, ib = summarize_items(va), summarize_items(vb)
            for key in sorted(set(ib) - set(ia), key=str):
                print(f'{k}: + id={key[0]} {key[1]!r}')
            for key in sorted(set(ia) - set(ib), key=str):
                print(f'{k}: - id={key[0]} {key[1]!r}')
            for key in sorted(set(ia) & set(ib), key=str):
                if ia[key] != ib[key]:
                    print(f'{k}: ~ id={key[0]} {key[1]!r}')
        else:
            print(f'{k}: changed')


def main(argv=None):
    ap = argparse.ArgumentParser(prog='bk.py', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)

    def mut(p):
        p.add_argument('--dry-run', action='store_true')
        p.add_argument('--force', action='store_true')
        p.add_argument('--set', action='append', default=[], metavar='/addr=value')

    p = sp.add_parser('summary'); p.add_argument('show'); p.add_argument('--limit', type=int, default=12); p.set_defaults(f=cmd_summary)
    p = sp.add_parser('find'); p.add_argument('show')
    p.add_argument('manager', help='a root manager name, or any nested path accepted by get/set (e.g. "2dPlans/@Stage/paths")')
    p.add_argument('--name'); p.add_argument('--id')
    p.add_argument('-r', '--recursive', action='store_true', help='search the whole subtree under PATH, not just its direct items')
    p.set_defaults(f=cmd_find)
    p = sp.add_parser('get'); p.add_argument('show'); p.add_argument('path'); p.add_argument('--raw', action='store_true'); p.set_defaults(f=cmd_get)
    p = sp.add_parser('schema'); p.add_argument('show_or_class'); p.add_argument('path', nargs='?'); p.add_argument('--json', action='store_true'); p.set_defaults(f=cmd_schema)
    p = sp.add_parser('tree'); p.add_argument('name', help='class, e.g. Cuelist, or a root manager class'); p.add_argument('--depth', type=int, default=4); p.set_defaults(f=cmd_tree)
    p = sp.add_parser('add'); p.add_argument('show'); p.add_argument('path'); p.add_argument('--name'); p.add_argument('--type'); mut(p); p.set_defaults(f=cmd_add)
    p = sp.add_parser('set'); p.add_argument('show'); p.add_argument('path'); mut(p); p.set_defaults(f=cmd_set)
    p = sp.add_parser('del'); p.add_argument('show'); p.add_argument('path'); mut(p); p.set_defaults(f=cmd_del)
    p = sp.add_parser('lint'); p.add_argument('show'); p.add_argument('--limit', type=int, default=40); p.set_defaults(f=cmd_lint)
    p = sp.add_parser('renumber'); p.add_argument('show'); p.add_argument('manager'); p.add_argument('old'); p.add_argument('new'); mut(p); p.set_defaults(f=cmd_renumber)
    p = sp.add_parser('rename'); p.add_argument('show'); p.add_argument('path'); p.add_argument('newname'); mut(p); p.set_defaults(f=cmd_rename)
    p = sp.add_parser('channeltypes'); p.add_argument('show'); p.set_defaults(f=cmd_channeltypes)
    p = sp.add_parser('refs'); p.add_argument('show'); p.add_argument('--to'); p.set_defaults(f=cmd_refs)
    p = sp.add_parser('diff'); p.add_argument('a'); p.add_argument('b'); p.set_defaults(f=cmd_diff)
    a = ap.parse_args(argv)
    sch = Schema()
    try:
        if getattr(a, 'show', None) and a.cmd in ('add', 'set', 'del', 'renumber', 'rename'):
            lint_cache[a.show] = lint(Show(a.show).data, sch)
        return a.f(a, sch) or 0
    except BKError as e:
        print(f'error: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
