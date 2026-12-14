# Virtual faders and buttons

Two surfaces, both indexed by **page**:

- **Fader grid** (`virtualFaderCol`): one item per column. `/pageNumber` (0 = every page), `/colNumber`, and a column target (`/targetType` Cuelist|Effect|Carousel + `/targetID`). Each column has containers `fader` (one slider), `rotaries` (items), `aboveButtons`, `belowButtons` (items). The **index** of a rotary/button in its container is its number (1-based) as used by MIDI actions.
- **Button grid** (`virtualButton`): one item per cell: `/pageNumber`, `/rowNumber`, `/colNumber`, a target and an action.

How many columns, rotaries and buttons exist is a project setting, not implied by the items: `projectSettings/containers/virtualPlaybacksSettings` (`/faderCols`, `/rotaryNumber`, `/aboveButtonNumbers`, `/belowButtonNumbers`, `/buttonCols`, `/buttonRows`). Items beyond those counts are not shown.

## What a control does

A slider/button has `/targetType`: `disabled`, `Same as column` (use the column target), `Cuelist`, `Effect`, `Carousel`, `Mapper`, `Tracker` or `Generic Actions`, plus `/targetID`. The action is chosen by **one enum per target kind**, so set the one that matches: `/cuelistAction` (sliders: `HTP Level`, `LTP Level`, `Flash Level`, `Chaser Speed`, `Cross fade`, `Up fade`, `Down fade`; buttons: `Go`, `Off`, `Toggle`, `Flash`, `Swop`, `Load`, ...), `/effectAction`, `/carouselAction` (sliders `Size`/`Speed`, buttons `Start`/`Stop`/`Toggle`/`Flash`/...). Exact lists: `bk.py schema VirtualFaderSlider` / `VirtualFaderButton` / `VirtualButton`.

`Generic Actions` opens a `genericActions` container: a list of `Action` items (`bk.py schema Action` lists all types, e.g. `Go`, `Effect Start`, `Set Parameter Value`, `Send MIDI`). One control can run several actions with its value. This is the same action list MIDI mappings and cue tasks use.

Targets are ids: `--set /targetID=@cuelist:Main` (lint checks it against the manager chosen by `/targetType`). Set `/targetType` first in the same command line or earlier; `lint` cannot resolve the id otherwise.

## Facts to respect

- Set the action enum that matches the target kind; the others are ignored but stay in the file if you leave them.
- `/cueID` on a `Load`/`Go to` button: `-1` (default) prompts the cue window; otherwise a cue id of that cuelist.
- Fader position is not stored (the cuelist's `/htpLevel` etc. are the levels).
- Column-wide target: set it on the column and `Same as column` on the controls.

```bash test
bk add "$SHOW" cuelist --name Main
bk add "$SHOW" effect --name Pulse
bk add "$SHOW" virtualFaderCol --name "Col 1" --set /pageNumber=1 --set /colNumber=1 --set /targetType=Cuelist --set /targetID=@cuelist:Main
bk set "$SHOW" 'virtualFaderCol/@"Col 1"/virtualFaderSlider' --set "/targetType=Same as column" --set "/cuelistAction=HTP Level"
bk add "$SHOW" 'virtualFaderCol/@"Col 1"/aboveButtons' --set "/targetType=Same as column" --set /cuelistAction=Go
bk add "$SHOW" 'virtualFaderCol/@"Col 1"/rotaries' --set /targetType=Effect --set /targetID=@effect:Pulse --set /effectAction=Speed
bk add "$SHOW" virtualButton --set /pageNumber=1 --set /rowNumber=1 --set /colNumber=1 --set /targetType=Cuelist --set /targetID=@cuelist:Main --set "/cuelistAction=Load and Go"
bk set "$SHOW" projectSettings/virtualPlaybacksSettings --set /faderCols=9 --set /rotaryNumber=3 --set /aboveButtonNumbers=2
bk refs "$SHOW" --to cuelist
```

From `VirtualFaderAction.cpp`: the action's parameters depend on its action type: `Page` (0 = current page), `Column`, and `Number` (buttons and rotaries only, not faders) exist for fader/button/rotary actions; page up/down have none; go-to-page has `Target page`. The action type is fixed at creation (`--type`). Unverified in the app: a hand-written column's page binding; compare with a GUI-made column via `bk.py diff`.
