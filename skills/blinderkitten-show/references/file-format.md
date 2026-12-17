# File format essentials

Source of truth is the schema in `schema/` (`root.schema.json` and one `<Class>.schema.json` per node class, JSON Schema 2020-12). `bk.py tree <Class>` shows the structure, `bk.py schema <Class>` the parameters. This page only records what the schema cannot say.

## Node

`{niceName, type?, parameters[], containers{}, items[]}` plus UI noise (`editorIsCollapsed`, `viewOffset`, `viewZoom`, `owned`) that you can omit.

- `parameters` is an array of `{"value": v, "controlAddress": "/shortName"}`. The address is the camelCase of the UI label (`"Auto Follow"` → `/autoFollow`). Extra keys (`hexMode`, `enabled`) may appear and are kept.
- A parameter at its default is **not stored**. An enum's default is its first option, so an enum left at the first option is usually absent too (but present if the user ever touched it).
- `containers` keys are short names of child containers. Managers (anything with `items`) hold an `items` array; item order is display order.
- `type` on an item is the class/type string. Polymorphic managers (`interfaces`, actions) need it to pick the class: `bk.py schema Action` lists the types per class.
- Items that were never given a name by the user are saved with generic `niceName`s (`Value`, `Selection`, `Channel 1`); they are addressed by index, not name.

## Ids and names

- Objects that other objects point at have `/id` (cuelist, preset, group, fixture, effect, carousel, layout, ...). The default is 1, so the first item often has no `/id` entry.
- Cuelist/Preset/Group/Fixture/Layout/Effect...: `/name` is the plain name, `niceName` is `"<id> - <name>"`. `bk.py add --name` writes both.
- Cue ids are floats (`1`, `4.5`) and unique per cuelist, not globally.
- References: by id (`cuelistID`, group id in a selection) or by **path** for fixture types, interfaces and multiplicators: `"/alphaBeam700"` is `/` + the short name of the target's `niceName`. Renaming the target breaks the path: use `bk.py rename`.
- Channel types are paths too: `/color/channelTypes/red` = channel family `color`, channel type `red` (short names from `channelFamilies`). Not rewritten on rename and not checked by `lint`.
- `bk.py refs SHOW` lists every reference the schema knows (`x-ref` keyword); a reference not listed there is not tracked.

## Curves (Automation)

Curve containers (`offCurve`, effect rows' `curve`, fade curves) store their keys twice in saved files: once as `containers.key`, `containers.key1`... and once in `items`. The app rebuilds from `items`. Prefer copying a curve from an existing show; hand-written keys are unverified in the app.

## What lint does and does not know

Schema validity (`jsonschema` installed), duplicate ids, dangling `x-ref` ids and path names. It does not know semantic validity (a fader pointing at a cuelist that has no cues is fine), cue ids, or channel-type paths.
