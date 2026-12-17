---
name: blinderkitten-show
description: Build or edit BlinderKitten lighting-console show files (.olga, one-line JSON) by script instead of the GUI. Use for MIDI input mapping and feedback, virtual faders and buttons and their actions, cuelists/cues/commands, effects and carousels, patching fixtures to DMX channels and bulk remaps, placing fixtures on a layout, presets and groups, and turning a DMX channel table into a fixture type. Also for renumbering or renaming show objects safely and for linting a show file.
---

# BlinderKitten show files

Pinned to upstream BlinderKitten **1.0.1b99** (`references/schema/STAMP`). Do not read BlinderKitten source or guess keys: the schema in `references/schema/` is generated from it. Fork-only features are not covered; unknown keys are reported by `lint`.

## The file

`*.olga` is one line of JSON: `{metaData, projectSettings, layout, <manager>: {items:[...]}, ...}`. One root key per manager (`interfaces`, `fixtureType`, `channelFamilies`, `group`, `preset`, `fixture`, `cuelist`, `effect`, `carousel`, `virtualButton`, `virtualFaderCol`, ...). Every node is a container:

```
{"niceName": "3 - Main", "type": "Cuelist",
 "parameters": [{"value": 0.5, "controlAddress": "/htpLevel"}],   // array, NOT an object
 "containers": {"cues": {"items": [ ...nodes... ]}}}              // child containers by short name
```

Rules that prevent silent corruption (details in `references/file-format.md`):

1. **Defaults are omitted.** A parameter equal to its default is absent; a wrong address is silently ignored by the app. `bk.py set/add` handle both.
2. **Enum values are the option label** exactly as shown in the UI (`"Immediate"`), never an index. An enum left at its first option (the default) may be absent from the file, which means the first option.
3. **Refer by name, not remembered id.** Ids are user-renumbered. Use `@"Name"`, `@group:Name`; renumber/rename only with `bk.py renumber|rename`, which rewrite every referrer.
4. **Items with an `/id`**: new id is max+1 in that manager (done by `add`); `niceName` is `"<id> - <name>"` and `/name` holds the plain name (done by `add`).
5. **BlinderKitten can stay open while you edit the file.** It only overwrites the file when the user hits save — if they don't save, your scripted edit is safe on disk. Only a save in the app clobbers it (and only from that point on): if that happens, redo the edit against the newly-saved file. Autosave (`<name>_autosave/autosave_N.olga`) is a separate file the app writes periodically on its own and is never the one `bk.py` reads or writes — ignore it unless you're specifically trying to recover unsaved in-app state the user describes but that isn't reflected in the main file yet.
6. **Only write parameters the BlinderKitten UI shows.** Some parameters are hidden in the editor (always, or depending on other settings, e.g. a Start task's `/fade`, a multi-attribute channel's `/fadeOrSnap`). A value in one still takes effect in the app but the user can neither see nor correct it. A hidden `/fade: 1` made Start tasks fire a second late in a real show. `bk.py` refuses to write hidden parameters or items in hidden containers, applies the same resets the app does when a setting hides something, and `lint` reports hidden values already in a file. Never bypass this with raw JSON or the library `param_set`. If a task seems to need a hidden parameter, tell the user instead; `references/schema/UI_HIDDEN.txt` lists what is hidden and when.

## Tool: `scripts/bk.py` (Python 3; `pip install jsonschema` for full lint — if plain `pip install` refuses with an "externally managed environment"/no-venv error, try `pip install --break-system-packages jsonschema` or `uv pip install --system jsonschema`)

Run `python3 scripts/bk.py --help`. Orientation first, then change, then verify:

| Need | Command |
|---|---|
| What is in the show | `summary SHOW`, `find SHOW cuelist --name Main`, `find SHOW '2dPlans/@Stage/paths' -r --name Par` (nested path, whole subtree), `get SHOW 'cuelist/@Main'` |
| What can I set | `tree Cuelist`, `schema Cue` (one class, compact), `schema Cue --json` |
| Create / change / delete | `add SHOW PATH --name N --set /addr=value`, `set`, `del` |
| Safe id / name change | `renumber SHOW preset 3 30`, `rename SHOW 'fixtureType/@Bar' 'Wash Bar'` |
| Valid channel types in this show | `channeltypes SHOW` |
| Check | `lint SHOW` (schema, duplicate ids, dangling references), `refs SHOW --to group`, `diff A B` |

Paths: `ROOTKEY/seg/seg`: plain segment = child container; `@name`, `@#12` (by /id), `@[0]` (by index) = item of the current manager. Values: JSON if it parses, else a string; `@group:Name` becomes that group's id (or `/shortName` for path-referenced objects like fixture types and interfaces). Every write is validated, backed up to `SHOW.bak`, and refused if it introduces a problem; `--dry-run` previews.

## Which reference to open

| Task | File |
|---|---|
| Anatomy, ids, names, references, curves | `references/file-format.md` |
| MIDI input mapping, LED feedback | `references/midi-mapping.md` |
| Virtual faders/buttons, their actions | `references/virtual-controls.md` |
| Cuelists, cues, commands, tasks | `references/cuelists.md` |
| Effects and carousels | `references/effects.md` |
| Fixtures on the layout | `references/layout.md` |
| Patch fixtures to channels, bulk remap | `references/patch-remap.md` |
| Presets and groups | `references/presets-groups.md` |
| Fixture type from a channel table | `references/fixture-import.md` |
| Known traps | `references/pitfalls.md` |

## Workflow

1. `cp show.olga show.orig.olga` (BlinderKitten can stay open, see rule 5 above).
2. `summary` and `find`/`find --recursive` to see names, ids, and nested items; `tree`/`schema` for the class you are about to create.
3. Make changes with `add/set/del/renumber/rename`; prefer several small commands to one hand-edited JSON. For more than a handful of similar items, use the Python-library bulk pattern (`references/patch-remap.md`) instead of a shell loop, not just for speed — see that file for why.
4. `lint SHOW`, then `diff show.orig.olga SHOW` and report the diff to the user.
5. State plainly that nothing was run in the app: recipes are validated against the schema, not executed by BlinderKitten.

Updating to a new BlinderKitten version: maintainers run `maintainers/build_schema.sh <checkout>` and read `references/schema/DRIFT.txt`; this skill's text does not name parameters except in tested recipes.
