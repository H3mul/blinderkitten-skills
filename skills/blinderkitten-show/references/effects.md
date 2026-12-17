# Effects and carousels

**Effect** (`effect`): continuous modulation of channel values by curves. `curves` holds **rows** (`EffectRow`); a row has `selections` (who), `parameters` (`EffectParam`: which `/channelType`, `/size`, `/effectMode` Relative|Absolute|Attracted, `/wings`, `/blocks`, `/buddying`, spread/offset) and a `curve` (an Automation curve: the waveform). Effect-level: `/speed` (cycles/min), `/size` 0..1 master, `/layer`, `/fadeIn`/`/fadeOut`, `/soloPool` (only one running per pool), `speedMultiplicators`/`sizeMultiplicators` (links to a multiplicator).

**Carousel** (`carousel`): step sequencer. `rows` (`CarouselRow`) have the same wave-distribution fields as `EffectRow` (`/elementsSpread`, `/firstElementPosition`, `/wings`, `/blocks`, `/buddying`) — a carousel's steps ripple across the row's fixtures and subfixtures exactly like an effect's curve does; `/elementsSpread=1` (the default) is already a full spread. `steps` (`CarouselStep`: `/stepDuration`, `/fade`, `commandValue` = the values applied in that step, same item class as cue values; `automation` curve for the transition). Same speed/size/layer/solo-pool controls as effects.

Both are started and scaled by a virtual fader/button (`references/virtual-controls.md`), by an action on a MIDI mapping, or by a cue task. They are referenced **by id**: `@effect:Name`, `@carousel:Name`.

Facts to respect:
- Rows select with the same `CommandSelection` item as cues: group or fixture ids, ranges via `/thru` + `/lastID`.
- The `curve` of an effect row is created by the app with sensible default keys when absent; do not hand-write keys (see `file-format.md`, Curves). To use a specific waveform, copy a row from a show that has it.
- Carousel step values use `/valueType` and `/channelType` like cue values; set `/valueType` explicitly.
- `/soloPool` is shared across cuelists, effects and carousels with the same number.

```bash test
bk add "$SHOW" fixtureType --name Par
for n in 1 2 3 4; do bk add "$SHOW" fixture --name "Par $n" --set '/fixtureType=@fixtureType:Par'; done
bk add "$SHOW" group --name US-OUT
bk add "$SHOW" 'group/@US-OUT/selections' --set /targetType=Fixture --set /id=1 --set /thru=true --set /lastID=4
bk add "$SHOW" effect --name Pulse --set /speed=30
bk add "$SHOW" 'effect/@Pulse/curves'
bk add "$SHOW" 'effect/@Pulse/curves/@[0]/selections' --set /targetType=Group --set /id=@group:US-OUT
bk add "$SHOW" 'effect/@Pulse/curves/@[0]/parameters' --set /channelType=/dimmer/channelTypes/intensity --set /size=0.8
bk add "$SHOW" carousel --name Flip --set /speed=60
bk add "$SHOW" 'carousel/@Flip/rows'
bk add "$SHOW" 'carousel/@Flip/rows/@[0]/selections' --set /targetType=Group --set /id=@group:US-OUT
bk add "$SHOW" 'carousel/@Flip/rows/@[0]/steps' --set /stepDuration=1
bk add "$SHOW" 'carousel/@Flip/rows/@[0]/steps/@[0]/commandValue' --set "/valueType=Raw Values" --set /channelType=/dimmer/channelTypes/intensity --set /value=1
bk add "$SHOW" preset --name Red --set "/type=Same Channels type"
bk add "$SHOW" 'carousel/@Flip/rows/@[0]/steps' --set /stepDuration=1 --set /fade=1
bk add "$SHOW" 'carousel/@Flip/rows/@[0]/steps/@[1]/commandValue' --set /valueType=Preset --set /idFrom=@preset:Red
bk refs "$SHOW" --to group
```

Unverified in the app: effect rendering of rows created without a `curve`; compare with a GUI-made effect via `bk.py diff`.
