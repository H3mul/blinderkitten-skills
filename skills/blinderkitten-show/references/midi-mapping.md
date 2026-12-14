# MIDI input mapping and LED feedback

A MIDI **interface** (`interfaces`, type `MIDI`) has two containers:

- `mappings`: one `MIDIMapping` per physical control. It says what arrives (`/type` Note|Control Change|Pitch wheel, `/pitchOrNumber` note or CC number, `/channel` 1-16 or 0 for all, `/mode` Linear|Encoder, ranges) and holds an `actions` container with one or more `Action` items that run when it arrives.
- `feedbacks`: one `MIDIFeedback` per output (LED, motor fader): it follows a **source** (`/sourceType`, `/sourcePage`, `/sourceColumn`, `/sourceNumber`, `/sourceRow`) and sends `/midiType` + `/midiPitchOrNumber` + a value per state (`/onValue`, `/offValue`, `/onLoadedValue`, `/currentCueValue`, `/genericActionValue`, each with its own channel).

`/device` is the pair of device names `[input, output]` as the OS lists them. The action types for surfaces (`bk.py schema Action`, class `VirtualFaderAction`): `Fader Move` (`/page` 0 = current, `/column`), `Above Button Press` / `Below Button Press` (`/page`, `/column`, `/number`), `Encoder Move` (`/page`, `/column`, `/number`), `Virtual Button Press` (page/row/col on the button grid), page up/down/go-to. Any other `Action` (cuelist, effect, preset, ...) can be bound the same way.

Numbering follows the virtual control's **index** (see `virtual-controls.md`): `/number` 1 is the first above-button or rotary in the column.

## Building a surface map

1. Get the controller's native numbers from its manual or by listening with the interface's `/autoAdd` on in the app; write them into a table (control, type, number).
2. One mapping per control, named by grid position (`Fader Col 3`, `Col 3 Button 1`), one action each.
3. One feedback per control that has an LED, mirroring the mapping's note.
4. `lint`, then diff against the old file.

## Facts to respect

- Mappings and feedbacks are **per control**, no wildcards; a 9-column controller needs ~60 mappings. Use a loop or the library (`patch-remap.md`) for tables.
- A "send all" / bank button on a controller can dump every knob as CCs on the same numbers as real controls: do not map it.
- `Encoder` mode needs the up/down ranges of the controller; `Linear` is for faders and pots.
- Feedback `/sourcePage` 0 means current page; `/onlyIfCurrentPage` restricts sending to when that page is shown.

```bash test
bk add "$SHOW" cuelist --name Main
bk add "$SHOW" interfaces --type MIDI --name MIDIMIX --set '/device=["MIDI Mix","MIDI Mix"]'
bk add "$SHOW" 'interfaces/@MIDIMIX/mappings' --name "Fader Col 1" --set "/type=Control Change" --set /pitchOrNumber=19 --set /channel=1 --set /mode=Linear
bk add "$SHOW" 'interfaces/@MIDIMIX/mappings/@"Fader Col 1"/actions' --type "Fader Move" --set /page=1 --set /column=1
bk add "$SHOW" 'interfaces/@MIDIMIX/mappings' --name "Col 1 Button 1" --set /type=Note --set /pitchOrNumber=1 --set /channel=1 --set /mode=Linear
bk add "$SHOW" 'interfaces/@MIDIMIX/mappings/@"Col 1 Button 1"/actions' --type "Above Button Press" --set /page=1 --set /column=1 --set /number=1
bk add "$SHOW" 'interfaces/@MIDIMIX/feedbacks' --name "LED Col 1 Button 1" --set "/sourceType=Virtual fader above button" --set /sourcePage=1 --set /sourceColumn=1 --set /sourceNumber=1 --set /midiType=Note --set /midiPitchOrNumber=1 --set /onValue=127
bk get "$SHOW" 'interfaces/@MIDIMIX/mappings/@[1]/actions/@[0]'
```

The `Action` parameter set depends on its `--type` (see `virtual-controls.md`, `schema VirtualFaderAction`); controller CC numbers come from the controller manual.
