# blinderkitten-skills

Agent skill for building and editing [BlinderKitten](https://github.com/norbertrostaing/BlinderKitten) show files (`*.olga`) by script, grounded in a schema generated from the upstream source.

- Pinned to upstream tag **1.0.1b99** (see `skills/blinderkitten-show/references/schema/STAMP`).
- `skills/blinderkitten-show/` is the whole skill (Agent Skills layout: `SKILL.md`, `references/`, `scripts/`, `assets/`).
- `maintainers/extract_schema.py` regenerates the schema from a checked-out tag. Not needed at use time.

Status: Tier 0 in progress (schema extractor, then generic `bk.py`). Design lives in the `bk-skills-repo` OpenSpec change (`blinderkitten` store).
