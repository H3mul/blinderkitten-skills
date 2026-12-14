"""Run: python3 -m unittest discover -s tests   (BK_CHECKOUT=/path/to/BlinderKitten-tag enables the corpus test)"""
import json, os, sys, tempfile, unittest, io, contextlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, 'skills', 'blinderkitten-show')
sys.path.insert(0, os.path.join(SKILL, 'scripts'))
import bk  # noqa: E402


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = bk.main(list(argv))
    return rc, out.getvalue(), err.getvalue()


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.f = os.path.join(self.d, 's.olga')
        json.dump({}, open(self.f, 'w'))
        os.environ.pop('BK_TEST', None)

    def show(self):
        return json.load(open(self.f))

    def test_stamp(self):
        self.assertIn('tag: 1.0.1b99', open(os.path.join(SKILL, 'references/schema/STAMP')).read())

    def test_add_ids_and_defaults(self):
        self.assertEqual(run('add', self.f, 'group', '--name', 'A', '--force')[0], 0)
        self.assertEqual(run('add', self.f, 'group', '--name', 'B', '--force')[0], 0)
        items = self.show()['group']['items']
        self.assertEqual([i['niceName'] for i in items], ['1 - A', '2 - B'])   # niceName convention "<id> - <name>"
        self.assertEqual(items[0]['parameters'], [{'value': 'A', 'controlAddress': '/name'}])   # id 1 is the default, omitted
        self.assertIn({'value': 2, 'controlAddress': '/id'}, items[1]['parameters'])

    def test_set_default_drops_entry_and_validates(self):
        run('add', self.f, 'cuelist', '--name', 'L', '--force')
        rc, _, err = run('set', self.f, 'cuelist/@L', '--set', '/htpLevel=0.5', '--force')
        self.assertEqual(rc, 0)
        self.assertIn({'value': 0.5, 'controlAddress': '/htpLevel'}, self.show()['cuelist']['items'][0]['parameters'])
        run('set', self.f, 'cuelist/@L', '--set', '/htpLevel=1', '--force')   # 1 is the default
        self.assertNotIn('/htpLevel', [p['controlAddress'] for p in self.show()['cuelist']['items'][0]['parameters']])
        rc, _, err = run('set', self.f, 'cuelist/@L', '--set', '/nope=1', '--force')
        self.assertEqual(rc, 2)
        self.assertIn('unknown parameter', err)

    def test_enum_and_ref(self):
        run('add', self.f, 'group', '--name', 'US-OUT', '--force')
        run('add', self.f, 'cuelist', '--name', 'L', '--force')
        run('add', self.f, 'cuelist/@L/cues', '--force')
        rc, _, err = run('set', self.f, 'cuelist/@L/cues/@#1', '--set', '/autoFollow=Nope', '--force')
        self.assertEqual(rc, 2)
        self.assertIn('Immediate', err)
        rc, _, _ = run('set', self.f, 'cuelist/@L/cues/@#1', '--set', '/autoFollow=Immediate', '--force')
        self.assertEqual(rc, 0)

    def test_duplicate_id_refused_and_file_unchanged(self):
        run('add', self.f, 'group', '--name', 'A', '--force')
        before = open(self.f).read()
        rc, _, err = run('add', self.f, 'group', '--name', 'B', '--set', '/id=1', '--force')
        self.assertEqual(rc, 2)
        self.assertEqual(open(self.f).read(), before)

    def test_stale_write_refused(self):
        run('add', self.f, 'group', '--name', 'A', '--force')
        show = bk.Show(self.f)
        os.utime(self.f, ns=(1, 1))
        with self.assertRaises(bk.BKError):
            show.save()


class Refs(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.f = os.path.join(d, 's.olga')
        json.dump({}, open(self.f, 'w'))
        for a in (['add', self.f, 'group', '--name', 'US-OUT'], ['add', self.f, 'group', '--name', 'FOH'],
                  ['add', self.f, 'cuelist', '--name', 'L'], ['add', self.f, 'cuelist/@L/cues'],
                  ['add', self.f, 'cuelist/@L/cues/@#1/commands'],
                  ['add', self.f, 'cuelist/@L/cues/@#1/commands/@[0]/selections', '--set', '/targetType=Group', '--set', '/id=@group:FOH'],
                  ['add', self.f, 'fixtureType', '--name', 'Bar 4'],
                  ['add', self.f, 'fixture', '--name', 'F1', '--set', '/fixtureType=@fixtureType:Bar 4']):
            rc, _, err = run(*a, '--force')
            self.assertEqual(rc, 0, (a, err))

    def test_name_resolution_and_lint_clean(self):
        d = json.load(open(self.f))
        sel = d['cuelist']['items'][0]['containers']['cues']['items'][0]['containers']['commands']['items'][0]['containers']['selections']['items'][0]
        self.assertIn({'value': 2, 'controlAddress': '/id'}, sel['parameters'])
        self.assertIn({'value': '/bar4', 'controlAddress': '/fixtureType'}, d['fixture']['items'][0]['parameters'])
        self.assertEqual(run('lint', self.f)[0], 0)

    def test_dangling_blocks_delete(self):
        before = open(self.f).read()
        rc, _, err = run('del', self.f, 'group/@FOH', '--force')
        self.assertEqual(rc, 2)
        self.assertIn('no group with id 2', err)
        self.assertEqual(open(self.f).read(), before)

    def test_renumber_rewrites_referrers(self):
        self.assertEqual(run('renumber', self.f, 'group', '2', '7', '--force')[0], 0)
        d = json.load(open(self.f))
        self.assertEqual(bk.dangling(d, bk.Schema()), [])
        self.assertIn({'value': 7, 'controlAddress': '/id'}, d['group']['items'][1]['parameters'])
        self.assertEqual(run('renumber', self.f, 'group', '7', '1', '--force')[0], 2)   # 1 is taken

    def test_rename_rewrites_path_refs(self):
        self.assertEqual(run('rename', self.f, 'fixtureType/@Bar 4', 'Wash Bar', '--force')[0], 0)
        d = json.load(open(self.f))
        self.assertIn({'value': '/washBar', 'controlAddress': '/fixtureType'}, d['fixture']['items'][0]['parameters'])
        self.assertEqual(bk.dangling(d, bk.Schema()), [])


@unittest.skipUnless(os.environ.get('BK_CHECKOUT'), 'set BK_CHECKOUT to a b99 checkout')
class Corpus(unittest.TestCase):
    def test_upstream_shows_validate(self):
        co = os.environ['BK_CHECKOUT']
        for rel in ('Ressources/newFileContent.olga', 'SharedData/captureStudent.olga'):
            data = json.load(open(os.path.join(co, rel)))
            errs = bk.schema_errors(data, bk.Schema())
            self.assertEqual(errs, [], rel)


if __name__ == '__main__':
    unittest.main()
