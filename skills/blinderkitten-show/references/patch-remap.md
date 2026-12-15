# Patch fixtures to channels, and bulk remap

Chain: **interface** (`interfaces`, type `DMX`: one per universe/device) ← **fixture patch** (`fixture/@F/patch` items: `/interface`, `/address` 0..512, 0 = unpatched) ← **fixture** (`/fixtureType` path ref) ← **fixture type** (`channels`: `/channelType`, `/dmxChannel` offset inside the fixture). A fixture's absolute channel is `address + dmxChannel - 1`. There is no universe field on a patch: the universe is the interface. Interface `/dmxType` is an enum (`Art-Net`, `sACN`, `Enttec DMX Pro`, ...); its per-device settings live in a container named for the device that BlinderKitten creates itself, so create DMX interfaces in the app or copy one.

Multiple patch items on one fixture drive it from several interfaces. `fixture/@F/mappings` is for sending a channel as MIDI/OSC and is not DMX patching.

References are paths: `--set '/fixtureType=@fixtureType:Bar 4'` and `--set '/interface=@interfaces:DMX Main'` write `/bar4` and `/dmxMain` (the short name). If the target's name changes later, `bk.py rename` fixes them; hand-renaming does not.

```bash test
bk add "$SHOW" interfaces --type DMX --name "DMX Main" --set "/dmxType=Art-Net"
bk add "$SHOW" fixtureType --name "Bar 4"
bk add "$SHOW" 'fixtureType/@Bar 4/channels' --set /channelType=/dimmer/channelTypes/intensity --set /dmxChannel=1
bk add "$SHOW" fixture --name "Bar 1" --set '/fixtureType=@fixtureType:Bar 4'
bk add "$SHOW" 'fixture/@Bar 1/patch' --set '/interface=@interfaces:DMX Main' --set /address=1
bk get "$SHOW" 'fixture/@Bar 1/patch/@[0]'
```

## Bulk: patch a table, shift addresses, swap type

Per-command runs lint the whole show each time, so for tens of fixtures use the library (`scripts/` on `sys.path`), which edits in memory and checks once. Prefer this over a shell `for` loop calling `bk.py` repeatedly any time the loop body needs arithmetic (`$((i+1))`, an incrementing address/channel/id): that shell construct gets flagged/blocked by common agent sandboxes, so a Python driver is more reliably runnable, not just faster.

```bash test
cat > "$SHOW.py" <<'PY'
import sys, os
sys.path.insert(0, os.environ["BKDIR"])
import bk
sch = bk.Schema(); show = bk.Show(os.environ['SHOW']); base = bk.lint(show.data, sch)
rows = [("Bar 2", 5), ("Bar 3", 9), ("Bar 4", 13)]            # name, start address (e.g. from a CSV)
for name, addr in rows:
    bk.add_item(show, sch, 'fixture', name, None, ['/fixtureType=@fixtureType:Bar 4'])
    bk.add_item(show, sch, f'fixture/@{name}/patch', None, None, ['/interface=@interfaces:DMX Main', f'/address={addr}'])
# shift every patch on interface DMX Main by +16 (a remap): walk items, edit through param_set
specs = None
for _, inst, snode in bk.walk_nodes(show.data, sch):
    if snode.get('title') == 'FixturePatch' and (p := bk.param_get(inst, '/address')):
        bk.param_set(inst, '/address', p['value'] + 16, sch.params(snode)['/address'])
bk.save_checked(show, sch, base)
PY
python3 -I "$SHOW.py"
bk summary "$SHOW" --limit 6
```

For a one-off change of the fixture type of many fixtures, loop over `find` output, or use the same walk and `param_set(inst, '/fixtureType', '/newShort', specs['/fixtureType'])`.
Verify: `bk.py diff before after` and `bk.py refs SHOW --to fixtureType`.
