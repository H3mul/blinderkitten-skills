# Cuelists, cues, commands, tasks

```
cuelist/@L
  cues/@#1                     Cue (/id is a float, unique per cuelist)
    commands/@[0]              Command = WHAT to change
      selections/@[n]          WHO: targetType Fixture|Group, /id (+ /thru /lastID)
      values/@[n]              VALUE: /channelType + /value, or /valueType Preset + /idFrom
      timing                   fade/delay for this command (timingType enum)
    tasks / tasksOff           Task items run when the cue starts / is left (set another cuelist, effect, carousel...)
    timing                     the cue's own htp/ltp fade and delay
```

BlinderKitten records **commands, not DMX snapshots**: a cue says "group FOH, channel type intensity = 0.8". Tracking (`/tracking` on the cuelist: `None`, `Cuelist order`, `Call order`) decides whether values persist into later cues.

**Fading out when nothing drives a channel**: going to a cue (or leaving the cuelist) that no longer sets a channel releases it — and that release fades using the cuelist's own `/offTime` ("Default fade time used to off the cuelist"), not the leaving cue's `/timing/htpOutFade`. `/offTime` defaults to 0 (instant), so a blackout cue with no explicit command on a channel will snap that channel to 0 until you raise `/offTime`. Confirmed against the app: a cuelist left at `/offTime=0` snapped despite per-cue/per-command fades being set elsewhere.

Facts to respect:
- `/valueType` is an enum with no default: always set it (`Raw Values`, `Preset`, `Release`). `Release` clears the channel. Raw: `/channelType` path (`/dimmer/channelTypes/intensity`; the family and type must exist in `channelFamilies`) and `/value` 0..1 (0 is omitted by design). Preset: `/idFrom` (and `/idTo` with `/thru`) is a preset id; `--set /idFrom=@preset:Red` resolves the name.
- A selection's `/id` is a fixture id or group id depending on `/targetType`; `lint` checks it against the right manager.
- Cue order is the order of `items`; keep it sorted by `/id`. Appending with `add` and a manual `/id` does not reorder.
- `--name` on a cue sets only `niceName`; cues have no `/name`.
- Chaser, timecode, conductor and move-in-black are separate containers (`bk.py tree Cuelist`); take their parameters from `schema`.
- Cuelist level masters (`/htpLevel`, `/ltpLevel`, `/flashLevel`) are what virtual faders drive; a stored `/htpLevel` is a saved fader position.
- A `tasks`/`tasksOff` Task's `/targetID` accepts the same `@manager:Name` shorthand as other references: `--set '/targetID=@effect:Aurora'`, `@carousel:Name`, `@cuelist:Name` all resolve to the right id.

```bash test
bk add "$SHOW" fixtureType --name Par
for n in 1 2 3 4; do bk add "$SHOW" fixture --name "Par $n" --set '/fixtureType=@fixtureType:Par'; done
bk add "$SHOW" group --name FOH
bk add "$SHOW" 'group/@FOH/selections' --set /targetType=Fixture --set /id=1 --set /thru=true --set /lastID=4
bk add "$SHOW" preset --name Red --set "/type=Same Channels type"
bk add "$SHOW" cuelist --name Main --set /tracking=None
bk add "$SHOW" 'cuelist/@Main/cues' --set /id=1 --name Verse
bk add "$SHOW" 'cuelist/@Main/cues/@#1/commands'
bk add "$SHOW" 'cuelist/@Main/cues/@#1/commands/@[0]/selections' --set /targetType=Group --set /id=@group:FOH
bk add "$SHOW" 'cuelist/@Main/cues/@#1/commands/@[0]/values' --set "/valueType=Raw Values" --set /channelType=/dimmer/channelTypes/intensity --set /value=0.8
bk add "$SHOW" 'cuelist/@Main/cues/@#1/commands/@[0]/values' --set /valueType=Preset --set /idFrom=@preset:Red
bk add "$SHOW" 'cuelist/@Main/cues' --set /id=2 --name Chorus
bk add "$SHOW" 'cuelist/@Main/cues/@#2/tasks' --set /targetType=Cuelist --set /targetID=@cuelist:Main --set /cuelistAction=HTP\ Level --set /targetValue=0.5
bk refs "$SHOW" --to group
```

Check: `bk.py get SHOW 'cuelist/@Main/cues/@#1/commands/@[0]/values/@[0]'`; `lint`; `diff`.
**Task timing** (`Cue::go`, `Brain::startTask`, `RunningTask::update`): a cue's `tasks` start at GO, not when its fade-in ends; the cue's own delay/fade times do not gate them. Each task has its own `/delay` (seconds after GO) and `/fade` (ramp for level/size/speed actions; start/stop-type actions hide the field in the UI but **still honour a stored `/fade`**: the task fires only when that fade ends, so a leftover `/fade: 1.0` on a Start task delays it by 1 s. Always write `/fade` 0 for start/stop tasks). Default `/delay` 0 and `/fade` 0 means fire immediately. `tasksOff` run when the cue is left (the next GO or an off). `/forceFade` (enable toggle) only forces the fade of a cuelist the task starts.

`/targetValue` (from `Task.cpp`): 0..1 for the level/size actions (`htplevel`, `ltplevel`, `flashlevel`, `size`), 0..unbounded for `speed` (bundle speed is capped at 2000), and ignored (hidden) for start/stop/go-type actions. Which action fields apply follows `/targetType`; unused ones are ignored. Cues are re-sorted by `/id` (float) on load, so file order does not matter, but ids must be unique per cuelist.
