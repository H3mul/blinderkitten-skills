# Pitfalls

Collected from earlier scripted edits and from the save/load code.

1. **A save in Olga overwrites the file**, but only when it actually happens — the app being open is not itself a hazard, so `bk.py` only guards against a save that already occurred (file's mtime changed since it was read; `--force` overrides). If the user mentions an edit made in the app that isn't on disk yet, that's because they haven't saved, not because `bk.py` needs the app closed first. When the user says they overwrote your edit (saved in the app after or while you had changes staged): do not blindly replay the whole original command batch — a save in the app usually keeps most scripted changes (it saves its in-memory model, which was loaded from your edited file) and only loses whatever the user was actively changing at save time. Re-inspect the current file against the expected end state (`find`/`get` each piece you added) and reapply only what is actually missing.
2. **Wrong keys load silently as defaults.** A mistyped `controlAddress` is ignored by the app; only `lint` (schema) notices. Never skip lint.
3. **Ids are renumbered by users in the UI** and by you if you use `renumber`. Do not remember ids across sessions: resolve by name (`@"Name"`, `@group:Name`) each time. Preset ids changed by hand (Red 22 → 19) broke saved scripts before.
4. **Default omission**: reading a show, an absent `/id` is 1, an absent `/value` is 0. Reading raw JSON and comparing to a number fails on the first item. Use `bk.py get` (defaults filled in).
5. **Enums are stored by option label** and have no default, so an enum you do not write takes whatever the app constructor picks. Set the ones that matter (`/valueType`, `/targetType`, action enums).
6. **Path references use the short name** (`/alphaBeam700`). Renaming a fixture type, interface or multiplicator by editing `niceName` leaves dangling paths. Use `bk.py rename`. Short names are case-sensitive in the app; lint compares case-insensitively.
7. **Channel types are paths into this show's families**; a chart function with no matching type needs a new type first, or the channel does nothing.
8. **Cue ids are floats and scoped to the cuelist**; cue references (`/cueID`, `/nextCueID`) are not tracked by lint or `renumber`.
9. **Range selections** (`/id` + `/thru` + `/lastID`, `/idFrom`/`/idTo`) mean every id in between. `renumber` warns when the renumbered id sits inside a range, and it does not extend or split ranges.
10. **Curves are stored twice** (`containers` keys and `items`); hand-written curve keys are unverified.
11. **Send-all / bank buttons on MIDI controllers** emit CCs that collide with real controls; never map them.
12. **UI-only noise** (`viewOffset`, `viewZoom`, `editorIsCollapsed`, `listSize`, `viewUIPosition`) can be omitted; do not copy it between items.
13. **Fork/other versions**: this skill describes upstream 1.0.1b99. Newer or forked builds may have extra containers or parameters; `lint` reports them as unknown instead of guessing.
14. **A command/selection/value left at schema defaults passes `lint` clean but does nothing.** The app lets you add a fixture to a cue in the GUI without ever picking a value (`/valueType` absent) or a target (`/targetType`/`/id` untouched, effectively "fixture 0") — `lint` only flags an *explicitly* set nonexistent id, not an implicitly-default one, so these silently-broken items look like normal items. When a cue or effect "does nothing," check `bk.py get` on its selections/values for missing enums or default ids before looking anywhere else.
