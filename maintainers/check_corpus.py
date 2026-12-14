#!/usr/bin/env python3
"""Validate show files against a generated schema dir and print a de-duplicated error summary.
    check_corpus.py SCHEMA_DIR show.olga [...]
"""
import json, os, re, sys, collections
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

def registry(d):
    r = Registry()
    for f in os.listdir(d):
        if f.endswith('.schema.json'):
            s = json.load(open(os.path.join(d, f)))
            r = r.with_resource(s['$id'], Resource.from_contents(s))
    return r

def main():
    d, shows = sys.argv[1], sys.argv[2:]
    root = json.load(open(os.path.join(d, 'root.schema.json')))
    v = Draft202012Validator(root, registry=registry(d))
    for p in shows:
        inst = json.load(open(p))
        c = collections.Counter()
        ex = {}
        for e in v.iter_errors(inst):
            path = '/'.join(re.sub(r'^\d+$', '#', str(x)) for x in e.absolute_path)
            msg = e.message[:140]
            k = (path, msg)
            c[k] += 1
            ex.setdefault(k, e)
        print(f'{p}: {sum(c.values())} errors, {len(c)} distinct')
        for (path, msg), n in c.most_common(40):
            print(f'  {n:5d} {path}: {msg}')

main()
