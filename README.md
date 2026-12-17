# blinderkitten-skills

Agent skill for building and editing [BlinderKitten](https://github.com/norbertrostaing/BlinderKitten) show files (`*.olga`) by script, grounded in a schema generated from the upstream source.

- Pinned to upstream tag **1.0.1b99** (see `skills/blinderkitten-show/references/schema/STAMP`).
- `skills/blinderkitten-show/` is the whole skill (Agent Skills layout: `SKILL.md`, `references/`, `scripts/`, `assets/`).
- `maintainers/extract_schema.py` regenerates the schema from a checked-out tag. Not needed at use time.

## Install

Claude Code, interactively (slash commands):

```
/plugin marketplace add H3mul/blinderkitten-skills
/plugin install blinderkitten-skills@blinderkitten-skills
```

Claude Code, from a shell (same effect, for scripting/CI):

```
claude plugin marketplace add H3mul/blinderkitten-skills
claude plugin install blinderkitten-skills@blinderkitten-skills
```

Other agents that read Agent Skills folders (OpenCode, Codex/ChatGPT): copy or symlink `skills/blinderkitten-show/` into the agent's skills directory. The folder is self-contained (schema, references, `scripts/bk.py`). `bk.py` needs Python 3; `pip install jsonschema` enables schema validation in `lint`.

### Reinstall / force update

Claude Code caches a marketplace plugin's files; pulling a new commit with `marketplace update` alone does not always refresh an already-installed plugin's cache. To force a clean reinstall:

```
claude plugin uninstall blinderkitten-skills@blinderkitten-skills && rm -rf ~/.claude/plugins/cache/blinderkitten-skills/blinderkitten-skills && claude plugin marketplace update blinderkitten-skills && claude plugin install blinderkitten-skills@blinderkitten-skills
```

Restart Claude Code (or start a new session) afterwards — plugin changes apply on the next session, not the current one.

Status: Tier 0 built (schema extractor, generic `bk.py`, cross-references, skill text with tested recipes). Design lives in the `bk-skills-repo` OpenSpec change (`blinderkitten` store). Not yet verified: marketplace install from GitHub, OpenCode/ChatGPT loading, and any recipe running inside BlinderKitten itself.

## Use (Tier 0)

```
python3 skills/blinderkitten-show/scripts/bk.py --help
bk.py summary show.olga
bk.py schema Cue                      # compact view of one class; --json for the raw JSON Schema
bk.py add show.olga group --name US-OUT
bk.py set show.olga 'cuelist/@Main/cues/@#2' --set /autoFollow=Immediate
bk.py refs show.olga --to group       # every reference and its target
bk.py renumber show.olga preset 3 30  # rewrites every reference to it
bk.py rename show.olga 'fixtureType/@Bar 4' 'Wash Bar'   # path refs use the short name
bk.py lint show.olga                  # needs `pip install jsonschema` for schema validation
```

Updating to a new BlinderKitten tag: check it out with its submodules, run `maintainers/build_schema.sh <checkout>`, read `skills/blinderkitten-show/references/schema/DRIFT.txt`, run the tests (recipes fail where a parameter disappeared).

Tests: `BK_CHECKOUT=/path/to/BlinderKitten-1.0.1b99 python3 -m unittest discover -s tests`
Regenerate the schema: `maintainers/build_schema.sh /path/to/BlinderKitten-<tag>` (submodule `juce_organicui` initialised).

## Known gaps

- Schema is extracted statically from C++; `maintainers/overrides.json` holds reviewed corrections (runtime-created containers). A few containers do not resolve a name (printed by the build as "unresolved").
- Cross-references (`x-ref` in the schema) are inferred by naming convention (`cuelistID`, `targetID` + `targetType`, `fixtureType` ...) with reviewed exceptions in `overrides.json`; `schema/DRIFT.txt` lists anything unclassified after a build. Cue ids (scoped per cuelist) are not tracked, and `renumber` warns when a from..to range spans the renumbered id.
- Upstream sample shows still contain a few legacy keys (`/outputRange`, `/id` on command values, `/isON`) that the schema reports as unknown.
- The schema embeds parameter descriptions copied from upstream source (GPL-3.0). Settle the repo licence before publishing.
