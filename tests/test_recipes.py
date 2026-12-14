"""Every ```bash test block in references/*.md is run (per file, in order, fresh empty show) so a schema change that breaks a recipe fails here.
Blocks use `bk` (bk.py) and "$SHOW"."""
import glob, os, re, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, 'skills', 'blinderkitten-show')
BK = os.path.join(SKILL, 'scripts', 'bk.py')


class Recipes(unittest.TestCase):
    pass


def make(md):
    def t(self):
        blocks = re.findall(r'```bash test\n(.*?)```', open(md).read(), re.S)
        if not blocks:
            self.skipTest('no recipe')
        d = tempfile.mkdtemp()
        show = os.path.join(d, 'show.olga')
        open(show, 'w').write('{}')
        script = f'set -e\nbk() {{ {sys.executable} -I {BK} "$@"; }}\nexport SHOW={show}\nexport BKDIR={os.path.dirname(BK)}\n' + '\n'.join(blocks) + '\nbk lint "$SHOW"\n'
        r = subprocess.run(['sh', '-c', script], capture_output=True, text=True, env={**os.environ, 'BK_NO_RUNNING_CHECK': '1'})
        self.assertEqual(r.returncode, 0, f'{md}\n--- stdout\n{r.stdout[-1500:]}\n--- stderr\n{r.stderr[-1500:]}')
    return t


for md in sorted(glob.glob(os.path.join(SKILL, 'references', '*.md'))):
    setattr(Recipes, 'test_' + os.path.basename(md)[:-3].replace('-', '_'), make(md))

if __name__ == '__main__':
    unittest.main()
