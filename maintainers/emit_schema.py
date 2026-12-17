#!/usr/bin/env python3
"""Step 2 of schema generation: model.json (from extract_model.py) -> JSON Schema draft 2020-12 files.

    emit_schema.py model.json OUT_DIR [--root-source Source/BKEngine.cpp]

One file per node class (root.schema.json, <Class>.schema.json, <Class>.<member>.schema.json for anonymous containers).
A node is an Organic UI container: {niceName, parameters:[{controlAddress,value}], containers:{short:node}, items:[node]}.
Custom keywords: x-ref (id parameters, added by overrides), x-labels (enum label->stored key), x-source (where it came from).
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from extract_model import to_short_name

BASE = 'https://blinderkitten-skills.local/schema/b99/'
GENERIC_NODE_KEYS = {
    'niceName': {'type': 'string'}, 'shortName': {'type': 'string'}, 'editorIsCollapsed': {'type': 'boolean'},
    'hideInEditor': {'type': 'boolean'}, 'hideInRemoteControl': {'type': 'boolean'}, 'customData': {},
    'owned': {'type': 'boolean'}, 'removable': {'type': 'boolean'}, 'includeTriggers': {'type': 'boolean'},
    'scripts': {}, 'viewOffset': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 2},
    'viewZoom': {'type': 'number'}, 'type': {'type': 'string'}, 'itemType': {'type': 'string'},
}
KIND_SCHEMA = {
    'int': {'type': 'integer'}, 'float': {'type': 'number'}, 'bool': {'type': 'boolean'}, 'string': {'type': 'string'},
    'enum': {'type': 'string'}, 'target': {'type': 'string'}, 'file': {'type': 'string'},
    'point2d': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 2},
    'point3d': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3},
    # ColorParameter serializes as [r, g, b, a] floats in 0..1, not the packed int the ctor's
    # addColorParameter(..., juce::Colour default) signature implies. Confirmed against real
    # show files (values BlinderKitten itself wrote), not just static extraction.
    'color': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4},
    'string-pair': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 2, 'maxItems': 2},
}


class Emitter:
    def __init__(self, model, overrides):
        self.m = model['classes']
        self.defs = model['factory_defs']
        self.ov = overrides
        self.out = {}      # filename -> schema
        self.unresolved = []

    # --- class helpers -------------------------------------------------
    def ancestors(self, name, seen=None):
        """name + bases that are known classes, most-derived first."""
        seen = seen or []
        if name in seen or name not in self.m:
            return seen
        seen.append(name)
        for b in self.m[name]['bases']:
            b = re.sub(r'<.*', '', b).split('::')[-1]
            self.ancestors(b, seen)
        return seen

    def type_of(self, cls):
        """Value of the item's "type" key when saved (best effort)."""
        for a in self.ancestors(cls):
            ts = self.m[a]['type_string']
            if ts and not ts.startswith('$'):
                return ts
            if ts:
                for b in self.ancestors(cls):
                    if self.m[b]['itemDataType']:
                        return self.m[b]['itemDataType']
                return cls
        return None

    def nice_of(self, cls):
        for a in self.ancestors(cls):
            if self.m[a]['nice']:
                return self.m[a]['nice']
        return None

    def item_class(self, cls):
        for a in self.ancestors(cls):
            if self.m[a]['item_type']:
                return self.m[a]['item_type']
        return None

    def short_of(self, owner_cls, member, member_type):
        """Container key under its parent."""
        for a in self.ancestors(owner_cls):
            c = self.m[a]
            if member in c.get('member_short', {}):
                return c['member_short'][member]
        nice = None
        takes_params = member_type in self.m and self.m[member_type].get('ctor_arg0') == 'var'   # VirtualFaderSlider(var params): "Fader" is not its name
        for a in ([] if takes_params else self.ancestors(owner_cls)):
            if member in self.m[a]['member_nice']:
                nice = self.m[a]['member_nice'][member]
                break
        if nice is None and member_type in self.m:
            nice = self.nice_of(member_type)
        for a in self.ancestors(member_type) if member_type in self.m else []:
            if self.m[a]['custom_short']:
                return self.m[a]['custom_short']
        if nice is None:
            self.unresolved.append(f'nice name of {owner_cls}.{member}')
            return None
        return to_short_name(nice)

    # --- id / path cross-references (x-ref), inferred then overridden -----
    @staticmethod
    def norm(x):
        return re.sub(r'[^a-z]', '', x.lower())

    def set_roots(self, roots):
        """roots: {rootKey: itemClass}; builds the name -> rootKey lookup used by the inference."""
        self.roots = roots
        self.root_names = {}
        for key, ic in roots.items():
            for n in {self.norm(key), self.norm(key).rstrip('s'), self.norm(ic or '')}:
                if n:
                    self.root_names.setdefault(n, key)
        self.item_roots = {ic: k for k, ic in roots.items() if ic}
        self.candidates = []   # unclassified id-like params, for the drift report
        self.ui_report = {}    # class -> hide programs, for UI_HIDDEN.txt

    def root_of_class(self, cls):
        for a in self.ancestors(cls):
            if a in self.item_roots:
                return self.item_roots[a]
        return None

    def infer_ref(self, cls, p, params):
        """-> x-ref dict or None. Conventions only; reviewed exceptions live in overrides.json."""
        short, kind = p['short'], p['kind']
        ov = self.ov.get('refs', {}).get(f'{cls}:/{short}')
        if ov is not None:
            return ov or None
        if kind in ('int', 'float'):
            m = re.fullmatch(r'(.+?)(?:ID|Id)(From|To)?', short)
            if m and m.group(1)[0].islower():
                key = self.root_names.get(self.norm(m.group(1)))
                if key:
                    return {'to': key, 'by': 'id'}
            if short == 'useAnother':
                key = self.root_of_class(cls)
                if key:
                    return {'to': key, 'by': 'id'}
            # id parameter whose meaning depends on a sibling enum (targetType / valueType)
            if re.fullmatch(r'(?:target)?[iI][dD](?:From|To)?|lastID|targetIDTo', short) and not (short == 'id' and self.root_of_class(cls) and False):
                for disc in ('/targetType', '/valueType'):
                    dp = params.get(disc)
                    if dp and dp[0]['kind'] == 'enum' and dp[0].get('options'):
                        if short == 'id' and self.root_of_class(cls):
                            continue   # a root item's own id
                        mp = {}
                        for o in dp[0]['options']:
                            key = self.root_names.get(self.norm(str(o['key'])))
                            if key:
                                mp[o['key']] = key
                        if mp:
                            return {'switch': disc, 'map': mp, 'by': 'id'}
        if kind == 'target':
            n = self.norm(short)
            for name, key in sorted(self.root_names.items(), key=lambda kv: -len(kv[0])):
                if len(name) >= 6 and n.endswith(name):
                    return {'to': key, 'by': 'shortName'}
        if kind in ('int', 'float', 'target') and re.search(r'(?:ID|Id)(?:From|To)?$', short) \
                and short not in ('id',) and not re.match(r'sub[fF]ixture', short) \
                and f'{cls}:/{short}' not in self.ov.get('not_refs', {}):
            self.candidates.append(f'{cls}:/{short}')
        return None

    # --- param schema --------------------------------------------------
    def param_entry(self, p, flags, xref=None):
        v = dict(KIND_SCHEMA[p['kind']])
        if p['kind'] in ('int', 'float'):
            if p.get('min') is not None and p['min'] > -2**31:
                v['minimum'] = p['min']
            if p.get('max') is not None and p['max'] < 2**31 - 1:
                v['maximum'] = p['max']
        if p.get('default') is not None and p['kind'] in ('int', 'float', 'bool', 'string'):
            v['default'] = p['default']
        if p['kind'] == 'enum' and p.get('options'):
            keys = [o['key'] for o in p['options']]
            if all(isinstance(k, str) for k in keys):
                v['enum'] = keys
                if not p['options'][0].get('no_select'):
                    # EnumParameter::addOption selects the first option as the default; a value equal to the default
                    # that the user never touched is omitted from the saved file
                    v['default'] = keys[0]
            else:
                v['x-dynamic-options'] = True
        if p.get('desc'):
            v['description'] = p['desc']
        if xref:
            v['x-ref'] = xref
        if flags.get('optional'):
            v['x-optional'] = True            # has an enable toggle: the entry carries "enabled"
            v['x-default-enabled'] = not flags.get('disabled', False)
        return {'if': {'properties': {'controlAddress': {'const': '/' + p['short']}}, 'required': ['controlAddress']},
                'then': {'properties': {'value': v}}}

    def collect_params(self, cls, member_owner=None):
        """Savable params for cls (with inherited), excluding ones owned by child member containers."""
        out = {}
        for a in reversed(self.ancestors(cls)):
            c = self.m[a]
            for p in c['params']:
                if p['kind'] in ('trigger',):
                    continue
                if (p.get('owner') or None) != member_owner:
                    continue
                fl = c['flags'].get(p['var'], {}) if p['var'] else {}
                if fl.get('isSavable') is False or fl.get('isControllableFeedbackOnly') is True:
                    continue
                out['/' + p['short']] = (p, fl)
        if member_owner is None and '/enabled' not in out:
            # every item/container can carry the enable toggle (ControllableContainer::enabled, saved as a parameter entry when false)
            out['/enabled'] = ({'kind': 'bool', 'short': 'enabled', 'default': True, 'desc': 'Item enabled (the checkbox on the item)', 'var': None}, {})
        return out

    def owned_members(self, cls):
        """member names that have params added through them (anonymous container members)."""
        s = set()
        for a in self.ancestors(cls):
            for p in self.m[a]['params']:
                if p.get('owner'):
                    s.add(p['owner'])
        return s

    # --- node emission -------------------------------------------------
    def ui_programs(self, cls):
        """Programs (from ui_visibility.py) that hide/show this class's parameters, with variable names mapped to short names."""
        byvar, enums = {}, {}
        for a in self.ancestors(cls):
            for p in self.m[a]['params']:
                if p.get('var') and not p.get('owner'):
                    byvar[p['var']] = p
        byc = {}     # child container members -> container key (hidden containers, e.g. logicalChannels while not multi-attribute)
        for a in self.ancestors(cls):
            for mem in self.m[a]['children']:
                mtype = None
                for aa in self.ancestors(cls):
                    if mem in self.m[aa]['members']:
                        mtype = self.m[aa]['members'][mem]
                        break
                short = self.short_of(cls, mem, re.sub(r'<.*', '', mtype or '').split('::')[-1])
                if short:
                    byc[mem] = '@' + short

        def conv(n):
            if not isinstance(n, list):
                return n
            k = n[0]
            if k in ('hide', 'setv') and n[1] in byc and n[1] not in byvar:
                return [k, byc[n[1]], conv(n[2])] if k == 'hide' else None
            if k == 'p':
                return ['p', byvar[n[1]]['short'], n[2]] if n[1] in byvar else ['unk']
            if k in ('hide', 'setv'):
                return [k, byvar[n[1]]['short'], conv(n[2])] if n[1] in byvar else None
            if k == 'if':
                a_, b_ = [x for x in map(conv, n[2]) if x], [x for x in map(conv, n[3]) if x]
                return ['if', conv(n[1]), a_, b_] if a_ or b_ else None
            if k == 'let':
                return ['let', n[1], conv(n[2])]
            return [k] + [conv(x) for x in n[1:]] if k in ('and', 'or', 'not', 'eq', 'ne') else n
        progs = []
        for a in reversed(self.ancestors(cls)):
            for f in self.m[a].get('ui', []):
                pr = [x for x in map(conv, f['prog']) if x]
                if pr:
                    progs.append({'ctor': f['ctor'], 'prog': pr})
        for p in byvar.values():
            if p['kind'] == 'enum' and p.get('options'):
                enums[p['short']] = {o['key']: (o['data'] if o.get('data') is not None else {'id': o['data_raw']} if o.get('data_raw') else o['key'])
                                     for o in p['options'] if isinstance(o.get('key'), str)}
        if progs:
            self.ui_report[cls] = progs
        return {'programs': progs, 'enums': enums} if progs else None

    def node(self, cls, fname, member_owner=None, title=None, member_type=None):
        if fname in self.out:
            return fname
        self.out[fname] = None  # reserve (recursion guard)
        params = self.collect_params(cls, member_owner)
        props = dict(GENERIC_NODE_KEYS)
        sch = {'$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': BASE + fname,
               'title': title or cls, 'type': 'object', 'properties': props, 'additionalProperties': False,
               'x-source': sorted({f for a in self.ancestors(cls) for f in self.m[a]['files'] if f.endswith('.cpp')})[:2]}
        xt = self.type_of(cls) if member_owner is None else None
        if xt:
            sch['x-type'] = xt
        ui = self.ui_programs(cls) if member_owner is None else None
        if ui:
            sch['x-ui'] = ui
        if params:
            addrs = sorted(params)
            props['parameters'] = {'type': 'array', 'items': {
                'type': 'object', 'required': ['controlAddress'],
                'properties': {'controlAddress': {'enum': addrs}}, 'allOf': [self.param_entry(p, f, self.infer_ref(cls, p, params)) for _, (p, f) in sorted(params.items())]}}
        else:
            props['parameters'] = {'type': 'array', 'items': {'type': 'object'}}
        # child containers
        containers = {}
        if member_owner is not None:
            for a in self.ancestors(cls):
                for mem in self.m[a].get('owned_children', {}).get(member_owner, []):
                    mtype = None
                    for aa in self.ancestors(cls):
                        if mem in self.m[aa]['members']:
                            mtype = self.m[aa]['members'][mem]
                            break
                    base_t = re.sub(r'<.*', '', mtype or '').split('::')[-1]
                    short = self.short_of(cls, mem, base_t)
                    ref = self.member_node(cls, mem, mtype) if short else None
                    if ref:
                        containers[short] = {'$ref': ref}
        if member_owner is None:
            for a in self.ancestors(cls):
                c = self.m[a]
                for mem in [x for x in c['children'] if x != 'scriptManager']:
                    mtype = None
                    for aa in self.ancestors(cls):
                        if mem in self.m[aa]['members']:
                            mtype = self.m[aa]['members'][mem]
                            break
                    base_t = re.sub(r'<.*', '', mtype or '').split('::')[-1]
                    short = self.short_of(cls, mem, base_t)
                    if short is None:
                        continue
                    ref = self.member_node(cls, mem, mtype)
                    if ref:
                        containers[short] = {'$ref': ref}
        if containers:
            props['containers'] = {'type': 'object', 'properties': containers,
                                   'additionalProperties': True if any(a in self.ov.get('open_containers', {}) for a in self.ancestors(cls)) else False}
        else:
            props['containers'] = {'type': 'object'}
        if any(a in self.ov.get('open_containers', {}) for a in self.ancestors(cls)):
            props['containers']['additionalProperties'] = True
        # manager items
        ic = self.item_class(cls)
        if ic and member_owner is None:
            ref = self.item_node(ic)
            props['items'] = {'type': 'array', 'items': {'$ref': ref} if ref else {}}
        self.out[fname] = sch
        return fname

    def member_node(self, owner_cls, mem, mtype):
        """Schema file for a child container member."""
        mt = re.sub(r'<.*', '', mtype or '').split('::')[-1]
        generic = {'ControllableContainer', 'EnablingControllableContainer', 'BaseManager', 'GenericControllableManager'}
        if mt in self.m and mt not in ('ControllableContainer', 'EnablingControllableContainer'):
            # BaseManager<T> member: item class T
            m = re.match(r'BaseManager<\s*(\w+)\s*>', mtype or '')
            if m:
                fname = f'Manager.{m.group(1)}.schema.json'
                if fname not in self.out:
                    self.out[fname] = None
                    ref = self.item_node(m.group(1))
                    self.out[fname] = {'$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': BASE + fname,
                                       'title': f'Manager of {m.group(1)}', 'type': 'object',
                                       'properties': {**GENERIC_NODE_KEYS, 'parameters': {'type': 'array'}, 'containers': {'type': 'object'},
                                                      'items': {'type': 'array', 'items': {'$ref': ref} if ref else {}}},
                                       'additionalProperties': False}
                return fname
            return self.node(mt, f'{mt}.schema.json')
        m = re.match(r'(?:BaseManager|Manager)\s*<\s*(\w+)\s*>', mtype or '')
        if m:
            fname = f'Manager.{m.group(1)}.schema.json'
            if fname not in self.out:
                self.out[fname] = None
                ref = self.item_node(m.group(1))
                self.out[fname] = {'$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': BASE + fname,
                                   'title': f'Manager of {m.group(1)}', 'type': 'object',
                                   'properties': {**GENERIC_NODE_KEYS, 'parameters': {'type': 'array'}, 'containers': {'type': 'object'},
                                                  'items': {'type': 'array', 'items': {'$ref': ref} if ref else {}}},
                                   'additionalProperties': False}
            return fname
        if mt in generic or mt == '' or mt not in self.m:
            # anonymous container: params added through it belong here
            fname = f'{owner_cls}.{mem}.schema.json'
            return self.node(owner_cls, fname, member_owner=mem, title=f'{owner_cls}.{mem}')
        return None

    def poly(self, ic):
        """factory-registered subclasses of ic: [(type string, class)]"""
        if not hasattr(self, '_poly'):
            self._poly = {}
            for defs in self.defs.values():
                for d in defs:
                    for a in self.ancestors(d['class'], []):
                        self._poly.setdefault(a, []).append((d['type'], d['class']))
        return [(t, c) for t, c in self._poly.get(ic, []) if c != ic]

    def item_node(self, ic):
        if ic not in self.m:
            return None
        fname = f'{ic}.schema.json'
        subs = self.poly(ic)
        if not subs:
            self.node(ic, fname)
            return fname
        if fname not in self.out:
            self.out[fname] = None
            allof = []
            for t, c in sorted(set(subs)):
                cf = self.node(c, f'{c}.schema.json')
                allof.append({'if': {'properties': {'type': {'const': t}}, 'required': ['type']}, 'then': {'$ref': cf}})
            self.out[fname] = {'$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': BASE + fname,
                               'title': f'{ic} (polymorphic by "type")', 'type': 'object',
                               'properties': {'type': {'enum': sorted({t for t, _ in subs})}}, 'required': ['type'], 'allOf': allof}
        return fname


def main():
    model = json.load(open(sys.argv[1]))
    outdir = sys.argv[2]
    ov = json.load(open(os.path.join(os.path.dirname(__file__), 'overrides.json')))
    em = Emitter(model, ov)
    # root: managers registered on the engine
    src = open(os.path.join(sys.argv[3], 'Source/BKEngine.cpp')).read()
    roots = re.findall(r'addChildControllableContainer\(\s*(\w+)::getInstance\(\)\s*\)', src)
    props, req = {}, []
    rmap = {}
    for mgr in roots:
        if mgr in em.m:
            rmap[em.m[mgr]['custom_short'] or to_short_name(em.nice_of(mgr) or mgr)] = em.item_class(mgr)
    em.set_roots(rmap)
    for mgr in roots:
        if mgr not in em.m:
            continue
        nice = em.nice_of(mgr)
        short = em.m[mgr]['custom_short'] or to_short_name(nice or mgr)
        fname = em.node(mgr, f'{mgr}.schema.json')
        props[short] = {'$ref': fname}
    # projectSettings: containers BKEngine attaches to ProjectSettings (their params are added through the member containers)
    ps_props = {}
    for mem in re.findall(r'ProjectSettings::getInstance\(\)->addChildControllableContainer\(\s*&(\w+)\s*\)', src):
        nice = em.m['BKEngine']['member_nice'].get(mem)
        if not nice:
            em.unresolved.append(f'nice name of ProjectSettings member {mem}')
            continue
        fname = em.node('BKEngine', f'ProjectSettings.{mem}.schema.json', member_owner=mem, title=f'ProjectSettings: {nice}')
        ps_props[to_short_name(nice)] = {'$ref': fname}
    root = {'$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': BASE + 'root.schema.json',
            'title': 'BlinderKitten show file (.olga)', 'type': 'object',
            'properties': {'metaData': {'type': 'object'}, 'projectSettings': {'type': 'object', 'properties': {'containers': {'type': 'object', 'properties': ps_props, 'additionalProperties': True}}}, 'layout': {'type': 'object'},
                           'dashboardManager': {'type': 'object'}, 'parrots': {'type': 'object'}, **props},
            'additionalProperties': False}
    em.out['root.schema.json'] = root
    os.makedirs(outdir, exist_ok=True)
    for f, s in em.out.items():
        if s is None:
            print('UNFILLED', f)
            continue
        with open(os.path.join(outdir, f), 'w') as fh:
            json.dump(s, fh, indent=1)
    cand = sorted(set(em.candidates))
    stale = [k for k in list(ov.get('refs', {})) + list(ov.get('not_refs', {})) if k.split(':')[0] not in em.m]
    with open(os.path.join(outdir, 'DRIFT.txt'), 'w') as fh:
        fh.write('unclassified id-like parameters (add to overrides.json refs or not_refs):\n' + '\n'.join('  ' + c for c in cand) + '\n')
        fh.write('stale overrides (class gone):\n' + '\n'.join('  ' + c for c in stale) + '\n')
        fh.write('add*Parameter calls not captured by any constructor model (parameters possibly missing from the schema):\n' + '\n'.join(f'  {k}: {v}' for k, v in sorted(model.get('uncaptured', {}).items())) + '\n')
        fh.write('unresolved container names:\n' + '\n'.join('  ' + u for u in sorted(set(em.unresolved))) + '\n')
    with open(os.path.join(outdir, 'UI_HIDDEN.txt'), 'w') as fh:
        fh.write('Parameters the BlinderKitten editor hides. ALWAYS = never shown; WHEN = hidden under the condition shown (the schema x-ui program is authoritative);\n'
                 'UNKNOWN = the condition was not understood (treated as "maybe visible"). bk.py refuses to write a hidden parameter and lint reports one.\n')
        for cls, progs in sorted(em.ui_report.items()):
            always, when, unk = set(), {}, set()
            def fmt(e):
                k = e[0]
                if k == 'lit': return json.dumps(e[1])
                if k == 'p': return e[1] + ('' if e[2] == 'data' else '.' + e[2])
                if k == 'id': return e[1]
                if k == 'unk': return '?'
                if k == 'not': return '!(' + fmt(e[1]) + ')'
                return '(' + fmt(e[1]) + {'and': ' && ', 'or': ' || ', 'eq': ' == ', 'ne': ' != '}[k] + fmt(e[2]) + ')'
            def walk(prog, guards, ctor):
                for st in prog:
                    if st[0] == 'hide':
                        e = st[2]
                        if e == ['lit', True] and ctor and not guards: always.add(st[1])
                        elif e == ['lit', False]: pass
                        else:
                            (unk if '?' in fmt(e) else set()).add(st[1])
                            when.setdefault(st[1], fmt(e) if not guards else ' && '.join(guards) + ' -> ' + fmt(e))
                    elif st[0] == 'if':
                        walk(st[2], guards + [fmt(st[1])], ctor); walk(st[3], guards + ['!' + fmt(st[1])], ctor)
            for f in progs:
                walk(f['prog'], [], f['ctor'])
            lines = [f'  ALWAYS {a}' for a in sorted(always)] + [f'  WHEN   {a}: hidden if {c}' + ('   [UNKNOWN]' if a in unk else '') for a, c in sorted(when.items()) if a not in always]
            if lines:
                fh.write(f'{cls}\n' + '\n'.join(lines) + '\n')
    print(len(cand), 'unclassified id-like params,', len(stale), 'stale overrides')
    print(len(em.out), 'schema files;', len(set(em.unresolved)), 'unresolved names')
    for u in sorted(set(em.unresolved))[:30]:
        print('  unresolved:', u)


if __name__ == '__main__':
    main()
