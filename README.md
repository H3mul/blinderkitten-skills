# blinderkitten-skills

Agent skill for building and editing [BlinderKitten](https://github.com/norbertrostaing/BlinderKitten) show files (`*.olga`) by script, grounded in a schema generated from the upstream source.

- Pinned to upstream tag **1.0.1b99** (see `skills/blinderkitten-show/references/schema/STAMP`).
- `skills/blinderkitten-show/` is the whole skill (Agent Skills layout: `SKILL.md`, `references/`, `scripts/`, `assets/`).
- `maintainers/extract_schema.py` regenerates the schema from a checked-out tag. Not needed at use time.

Status: Tier 0 in progress (schema extractor, then generic `bk.py`). Design lives in the `bk-skills-repo` OpenSpec change (`blinderkitten` store).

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

Tests: `BK_CHECKOUT=/path/to/BlinderKitten-1.0.1b99 python3 -m unittest discover -s tests`
Regenerate the schema: `maintainers/build_schema.sh /path/to/BlinderKitten-<tag>` (submodule `juce_organicui` initialised).

## Known gaps

- Schema is extracted statically from C++; `maintainers/overrides.json` holds reviewed corrections (runtime-created containers). A few containers do not resolve a name (printed by the build as "unresolved").
- Cross-references (`x-ref` in the schema) are inferred by naming convention (`cuelistID`, `targetID` + `targetType`, `fixtureType` ...) with reviewed exceptions in `overrides.json`; `schema/DRIFT.txt` lists anything unclassified after a build. Cue ids (scoped per cuelist) are not tracked, and `renumber` warns when a from..to range spans the renumbered id.
- Upstream sample shows still contain a few legacy keys (`/outputRange`, `/id` on command values, `/isON`) that the schema reports as unknown.
- The schema embeds parameter descriptions copied from upstream source (GPL-3.0). Settle the repo licence before publishing.
