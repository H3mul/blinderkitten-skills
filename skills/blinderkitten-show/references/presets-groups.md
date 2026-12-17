# Presets and groups

**Group** (`group`): a named set of fixtures. Its `selections` container holds `CommandSelection` items: `/targetType` `Fixture`, `/id` first id, `/thru` + `/lastID` for a range. Several selections add up. Cuelist commands, effects, carousels and presets all select through the same item class, so what you learn here applies to them.

**Preset** (`preset`): named values. `/type` picks the scope: `Same Channels type` (values apply to every fixture that has that channel type: the usual choice, one colour for all fixtures), `Fixture Type` (per fixture type), `SubFixture` (per fixture/subfixture id). Values live in `subfixtures/@[n]/values`, each `{/channelType, /value 0..1}`. `/value` 0 is the default and is not stored.

Use: commands reference presets by id (`CommandValue` with `/valueType` `Preset`, `/idFrom`, optional `/idTo`); palettes/Assistant tools are UI-only. A preset can alias another with `/useAnother`.

Organisation: ids are the only stable handle, names are display. Pick an id scheme (e.g. 1-99 colours, 100-199 gobos) and keep it; never renumber by hand, use `bk.py renumber SHOW preset 3 30` (rewrites cue values and aliases). `bk.py refs SHOW --to preset` shows every user.

```bash test
bk add "$SHOW" fixtureType --name Par
for n in 1 2 3 4; do bk add "$SHOW" fixture --name "Par $n" --set '/fixtureType=@fixtureType:Par'; done
bk add "$SHOW" group --name "US-OUT"
bk add "$SHOW" 'group/@US-OUT/selections' --set /targetType=Fixture --set /id=1 --set /thru=true --set /lastID=4
bk add "$SHOW" preset --name Red --set "/type=Same Channels type"
bk add "$SHOW" 'preset/@Red/subfixtures'
bk add "$SHOW" 'preset/@Red/subfixtures/@[0]/values' --set /channelType=/color/channelTypes/red --set /value=1
bk add "$SHOW" 'preset/@Red/subfixtures/@[0]/values' --set /channelType=/color/channelTypes/green
bk renumber "$SHOW" preset 1 30
bk get "$SHOW" 'preset/@#30'
```

Lint refuses a selection whose first or last id is **explicitly** set to a nonexistent fixture (create fixtures first) — it does not catch a selection left at its schema defaults (`/targetType`/`/id` never written, so effectively "fixture 0"). A selection or value the app created but you (or the user) never finished configuring in the GUI looks like a normal item and passes `lint` clean, but does nothing: check `bk.py get` on the selection/value itself for a missing `/valueType` or default `/id`/`/targetType`, not just that the item exists, when a command appears to have no effect.
Check: `bk.py lint`, then `bk.py get SHOW 'preset/@Red/subfixtures/@[0]'`.
Unverified in the app: how a preset behaves for fixtures lacking a listed channel type (the app ignores them).

## Turning an existing raw-id selection into a group

An effect row, a carousel row and a cue command each got their own `CommandSelection` with the same raw fixture range (`/id=1 /thru=true /lastID=10`), built before a shared group existed. Create the group with that same range, then repoint each existing selection at it in place — `add` is not needed again, `set` the selection item itself:

```bash test
bk add "$SHOW" effect --name Pulse --set /speed=30
bk add "$SHOW" 'effect/@Pulse/curves'
bk add "$SHOW" 'effect/@Pulse/curves/@[0]/selections' --set /targetType=Fixture --set /id=1 --set /thru=true --set /lastID=4
bk add "$SHOW" group --name Aurora
bk add "$SHOW" 'group/@Aurora/selections' --set /targetType=Fixture --set /id=1 --set /thru=true --set /lastID=4
bk set "$SHOW" 'effect/@Pulse/curves/@[0]/selections/@[0]' --set /targetType=Group --set '/id=@group:Aurora' --set /thru=false --set /lastID=0
bk get "$SHOW" 'effect/@Pulse/curves/@[0]/selections/@[0]'
```

Clear `/thru` and `/lastID` on each repointed selection — they are leftover range fields from the raw selection and are ignored for `targetType=Group`, but leaving them set is confusing when reading the file back. Membership is now editable in one place (the group) instead of duplicated across every selection.
