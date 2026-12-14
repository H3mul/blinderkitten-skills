# Placing fixtures on the layout

A **layout** (root key `2dPlans`) is a 2D plan: a view window plus **paths** (`paths` container, `BKPath` items). A path is a shape placed in the plan; its `selections` say which fixtures sit on it. There is no per-fixture x/y in the layout.

- Layout item: `/id`, `/name`, view window `/fromToX` `[min,max]` and `/fromToY`, `/gridSize`, `/gridSnapSize`, `/tilesScale`, `/textScale`, `/backgroundImage`, `/viewGrid`, `/viewOutput`.
- Path `/type`: `Point` (one fixture at `/position`), `Line` (`/position` to `/endPosition`), `Rod`, `Grid` (`/size`, `/numberPerLine`, `/orientation`, `/gridAngle`, `/zigZag`), `Circle` (`/radius`, `/fromAngle`..`/toAngle`), `Bezier` (handles), `Preset` (`/presetID` of a path preset). Fixtures are distributed along the path in selection order; `/spreadSubfixts` spreads sub-fixtures instead of whole fixtures.
- Path `selections`: the same `CommandSelection` items as groups and cues: `/targetType` Fixture, `/id`, `/thru` + `/lastID`. This is what the GUI creates when you drag a fixture onto the plan: a `Point` path named `Fixture <id>` with one selection.
- Per-path look: `/fillColor`, `/strokeColor`, `/customText`, `/labelPosition`.
- A layout is also a **selection source**: `CommandSelection` filters and Assistant tools use `/layoutID` (`--set /layoutID=@2dPlans:Stage`) to pick fixtures by place.
- Unrelated: a fixture's own `/position` and `/rotation` (metres, degrees) are 3D data for tracker/pixel tools, they do not move it on the plan.

Recipe for a rig: one `Grid` or `Line` path per truss, selection `thru` over the fixture ids in physical order, coordinates in the layout's own units (inside `/fromToX` and `/fromToY`, or off screen). Points for singles. Prefer few shapes over many points.

```bash test
bk add "$SHOW" fixtureType --name Par
for n in 1 2 3 4 5 6; do bk add "$SHOW" fixture --name "Par $n" --set '/fixtureType=@fixtureType:Par'; done
bk add "$SHOW" 2dPlans --name Stage --set '/fromToX=[-5.0, 5.0]' --set '/fromToY=[-1.0, 8.0]' --set /viewGrid=true
bk add "$SHOW" '2dPlans/@Stage/paths' --name "Back truss" --set /type=Line --set '/position=[-4.0, 7.0]' --set '/endPosition=[4.0, 7.0]'
bk add "$SHOW" '2dPlans/@Stage/paths/@"Back truss"/selections' --set /targetType=Fixture --set /id=1 --set /thru=true --set /lastID=4
bk add "$SHOW" '2dPlans/@Stage/paths' --name "Fixture 5" --set /type=Point --set '/position=[0.0, 1.0]'
bk add "$SHOW" '2dPlans/@Stage/paths/@"Fixture 5"/selections' --set /targetType=Fixture --set /id=5
bk get "$SHOW" '2dPlans/@Stage/paths/@"Back truss"'
```

From `BKPath.cpp`: `Line` spreads fixtures evenly from `/position` (first fixture in the selection) to `/endPosition` (last); one fixture sits at the midpoint. `Rod` is centred on `/position`, length `/rodSize`, rotated `/rodAngle`; it has no `/endPosition`. `/endPosition` is only used by `Line` and `Bezier`. The Y axis points up: `/fromToY` `[min,max]` puts max at the top of the view. Not checked in the app: rendering.
