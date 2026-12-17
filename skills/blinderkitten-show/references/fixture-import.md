# Fixture type from a DMX channel table

Input: a manufacturer's DMX chart (mode, channel number, function, value ranges). Output: one `fixtureType` item per **mode**.

## Mapping rules (from how BlinderKitten computes DMX channels)

- `channels` is an ordered list. **DMX numbering is derived from the order and each item's `/resolution`**: `8bits` uses 1 channel, `16bits` uses 2 (coarse then the next channel as fine), `Fine channel only` uses 1. The app recomputes `/dmxChannel` from this; write consistent values anyway (running counter starting at 1).
- A 16-bit function is **one** item with `/resolution=16bits`; do not add a second item for its fine channel. A separate fine channel (`Fine channel only`) is for charts that list fine apart from a coarse that is not adjacent: it must come after its coarse item with the **same `/channelType`**.
- There are no gaps: a chart channel that does nothing (reserved, "speed", "reset") still needs an item so later channels keep their numbers. Give it a harmless channel type from the show (see below).
- `/channelType` is a path into the show's `channelFamilies`: `bk.py channeltypes SHOW` lists the valid ones (`/color/channelTypes/red`). Map each chart function to an existing type; add a type to `channelFamilies` only when none fits (in the GUI or by cloning a type item). `lint` rejects unknown paths.
- Sub-ranges on one channel (colour wheel, gobo wheel, mode/macro channels): either
  1. **logical channels**: set `/multipleAttributesChannel=true` on the physical channel and add `logicalChannels` items, each with its own `/channelType`, `/dmxRange` `[lo, hi]` (DMX values), `/fadeOrSnap`, `/defaultValue`, `/highlightValue` and optional `/physicalRange`. The UI **hides** `/channelType`, `/defaultValue`, `/highlightValue`, `/fadeOrSnap`, `/physicalRange`, `/invertOutput`, `/killedBySWOP`, `/virtualMaster` and the curve on the physical channel once it is multi-attribute, and `bk.py` refuses to set them there: put them on the logical channels; or
  2. keep one channel type and drive it by value (DMX/255 at the middle of the range), naming the slots with `presets` of the fixture type. Simpler, and what shows built by hand usually do.
- `/defaultValue` and `/highlightValue` have an **enable toggle** and start disabled: a value is ignored unless the entry also has `"enabled": true`. `bk.py set` writes that automatically; raw JSON edits must too (`schema FixtureTypeChannel` marks them). `/defaultValue` (0..1) is the home value, e.g. 0.5 for pan/tilt centre, open-gobo for wheels; `/highlightValue` is the value used by Highlight. DMX value to 0..1 is `v/255` (`v/65535` for 16-bit).
- `/fadeOrSnap` `Snap` for wheels, gobos, macros, shutter; `Fade` for dimmer, colour mixing, pan/tilt.
- `/physicalRange` `[min, max]` (degrees) only informs the UI for pan/tilt/zoom.
- Multi-cell fixtures (pixel bars): `/subFixtureID` groups channels into sub-fixtures (0 = the fixture itself); repeat the cell's channels with ids 1..n. Each repeat needs its **own** `/fadeOrSnap` (and `/defaultValue`/`/highlightValue` if used) explicitly re-set — it is easy to set these correctly on cell 1 and then forget them on cells 2..n when duplicating a block of channels, since the field has no visible default and a missing one does not fail `lint`. After adding all cells, spot-check every intensity/colour channel across every `/subFixtureID` has `/fadeOrSnap=Fade` (not just the first cell).
- `virtualChannels` are channels with no DMX output (virtual dimmers/masters); `/virtualMaster` on a channel points at one.

## Procedure

1. Pick the mode from the chart; one fixture type per mode, named `Make Model (mode, NNch)`.
2. Build a table: DMX channel, function, resolution, range, default. Walk it in order, keep a running channel counter, assert it equals the chart's last channel.
3. `bk.py channeltypes SHOW`, map functions, list any without a match for the user.
4. Create the type, add channels in order (`add ... fixtureType/@T/channels`), logical channels or presets for wheels.
5. `lint`, then create a test fixture of the type and patch it (`patch-remap.md`).

```bash test
bk add "$SHOW" fixtureType --name "Spot 7 (9ch)"
C='fixtureType/@Spot 7 (9ch)/channels'
bk add "$SHOW" "$C" --set /channelType=/dimmer/channelTypes/intensity --set /dmxChannel=1 --set "/resolution=8bits" --set "/fadeOrSnap=Fade"
bk add "$SHOW" "$C" --set /channelType=/position/channelTypes/pan --set /dmxChannel=2 --set "/resolution=16bits" --set "/fadeOrSnap=Fade" --set /defaultValue=0.5 --set '/physicalRange=[0.0, 540.0]'
bk add "$SHOW" "$C" --set /channelType=/position/channelTypes/tilt --set /dmxChannel=4 --set "/resolution=16bits" --set "/fadeOrSnap=Fade" --set /defaultValue=0.5
bk add "$SHOW" "$C" --set /dmxChannel=6 --set "/resolution=8bits" --set /multipleAttributesChannel=true
bk add "$SHOW" "$C/@[3]/logicalChannels" --set /channelType=/color/channelTypes/color --set '/dmxRange=[0, 9]' --set /fadeOrSnap=Snap
bk add "$SHOW" "$C/@[3]/logicalChannels" --set /channelType=/color/channelTypes/color --set '/dmxRange=[10, 19]' --set /fadeOrSnap=Snap
bk get "$SHOW" "$C/@[1]"
```

From `Fixture.cpp`: logical channels become the sub-fixture's channels (`/dmxRange` scaled by /255, or /65535 for 16-bit); two channels of the same type in one sub-fixture log an error and the second is dropped, so one channel type per `/subFixtureID`. DMX numbers are recalculated from order and resolution whenever the channel list changes. Unverified in the app: that logical-channel ranges render a wheel as expected in the app; load the type and check the channel view. Not in the chart-to-type step: RDM, personality switching, and DMX value tables that need curves (`outCurve`).
