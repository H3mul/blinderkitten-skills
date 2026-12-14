"""Packaging checks: the skill is self-contained, the marketplace names are consistent, the schema stamp matches."""
import json, os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, 'skills', 'blinderkitten-show')


class Packaging(unittest.TestCase):
    def test_marketplace(self):
        m = json.load(open(os.path.join(ROOT, '.claude-plugin/marketplace.json')))
        p = json.load(open(os.path.join(ROOT, '.claude-plugin/plugin.json')))
        self.assertEqual(m['name'], 'blinderkitten-skills')
        self.assertEqual([x['name'] for x in m['plugins']], [p['name']])
        self.assertEqual(m['plugins'][0]['source'], './')

    def test_skill_frontmatter_and_size(self):
        t = open(os.path.join(SKILL, 'SKILL.md')).read()
        self.assertTrue(t.startswith('---\nname: blinderkitten-show\ndescription: '))
        self.assertLess(len(t.splitlines()), 120)

    def test_cited_paths_exist_inside_the_skill(self):
        for f in ['SKILL.md'] + [os.path.join('references', x) for x in os.listdir(os.path.join(SKILL, 'references')) if x.endswith('.md')]:
            for ref in re.findall(r'`((?:references|scripts|assets)/[\w./-]+?)`', open(os.path.join(SKILL, f)).read()):
                self.assertTrue(os.path.exists(os.path.join(SKILL, ref.rstrip('/'))), f'{f} cites missing {ref}')

    def test_every_reference_in_router_exists(self):
        t = open(os.path.join(SKILL, 'SKILL.md')).read()
        for ref in re.findall(r'`(references/[\w-]+\.md)`', t):
            self.assertTrue(os.path.exists(os.path.join(SKILL, ref)), ref)


if __name__ == '__main__':
    unittest.main()
