# Jump-height rule integration

**Status:** deferred.
**Origin:** subtask 55, 2026-05-15.
**Predecessor:** subtask 54 surfaced
  `depth_thresholds_m.jump_height_max = 2.13 m` as a NEW `_proposed: true`
  entry in `knowledge/species/chinook/adult/thresholds.json`.

## What the source says

USFWS-2024 Table 1 (lines 412–530), citing Matica 2020:

> *Chinook Salmon: Cited Jumping = Y; Measured/Obs Jump Height = 2.13 m.*

Bell-1991 §6 Exhibit A also lists adult chinook darting (= burst) speed
22 ft/s = 6.71 m/s; conservation of energy 0.5 v² / g gives a
theoretical jump height of v² / (2g) = 6.71² / 19.62 = 2.29 m —
consistent with the Matica-2020 / USFWS-2024 measured value of 2.13 m
(93% of theoretical max).

USFWS-2024 also documents adult Bull Trout anecdotal jumps of 0.6–2.4
m, with 1.5 m observed above beaver dams. Adult Bull Trout is a useful
cross-species comparison for context but not a chinook value.

## What FishFlow could do

Subtask 54 added the threshold value to `adult/thresholds.json` with
`_proposed: true`. The engine integration is what remains. Steps:

1. **Define a new rule_kind dispatcher** in
   `fishflow.biology.verdict_engine`: `jump_height`.
2. **Choose the geometry input source for max-vertical-drop**. Three
   options, each with trade-offs:
   - **(a) Per-template `max_drop_height_m` field** in
     `knowledge/templates/<template>/geometry_metadata.json`:
     `vertical_slot` = 0 (no jumps in this template); `pool_and_weir`
     = computed from per-pool drop; `culvert` = single drop from
     culvert inlet to receiving pool. Simple; template-author
     responsibility.
   - **(b) STL-side detector** (analogous to subtask 47's slot
     detection): walk the STL geometry to extract weir crest
     elevations + receiving pool floor elevations; max drop = max
     elevation delta along the streamwise path. Requires 3D STL
     (current MVP is 2D-extruded).
   - **(c) Compute from `slope_pct × pool_length_m`**: gives per-pool
     hydraulic drop, but only when discharge generates a head
     differential equal to the geometric drop. Less precise than (a)
     or (b); useful as a fallback when neither (a) nor (b) is
     populated.
3. **Wire the rule into `compute_verdict`'s dispatcher loop**: when
   `rule_kind == "jump_height"`, fetch the geometry-side max-vertical-
   drop and compare against the threshold.
4. **Remove `_proposed: true`** from the threshold entry.
5. **Add a test in `tests/test_verdict_engine.py`** pinning the new
   rule_kind dispatcher.

Schema sketch (rule definition):

```jsonc
{
  "jump_height_max": {
    "rule_kind": "jump_height",
    "value": 2.13,            // adult chinook ceiling (already exists)
    "geometry_input_source": "template.max_drop_height_m",  // option (a)
    "comparator": "<=",
    "source": "USFWS-2024 Table 1 (citing Matica 2020)",
    "confidence": "medium"
  }
}
```

UNASSESSED routing: when `geometry_input_source` returns None (e.g.,
vertical_slot template doesn't carry a `max_drop_height_m` field), the
rule routes to UNASSESSED with reason "no max vertical drop declared
for this template; jump_height rule not applicable".

## Why deferred

- **No non-vertical-slot template in MVP scope**: vertical-slot
  fishways don't require fish jumping (the slot allows continuous
  passage). The jump-height rule is biologically meaningless for the
  current active template family. Until a pool-and-weir / culvert /
  Denil template lands, the rule has no test surface.
- **Geometry input source decision needs Nate**: options (a) / (b) / (c)
  each carry different scope. (a) is fastest to ship; (b) is most
  rigorous but requires 3D STL geometry that the BYOM v1.x pipeline
  doesn't produce; (c) is a fallback that risks over-estimating drop
  when discharge < geometric capacity.
- **Subtask 54 spec hard rule (b)** explicitly forbade new rule_kind
  implementation in the biology-drafting subtask, deferring to a
  future generalist + biology coordination subtask. This note is the
  generalist's input to that future subtask.

## When to revisit

- When the first non-vertical-slot template lands (pool-and-weir is the
  most-cited alternative in Bell-1991 §32 + NMFS-2023 §5.5.2.2).
- When the perturbation harness adds a "per-pool drop height" axis
  for pool-and-weir templates.
- When a paid run on a pool-and-weir mesh produces a verdict that the
  user disputes on grounds of "but the fish can clearly jump this".

## Related future features

- `docs/future/multi_species_template_expansion.md` — the
  jump-height rule is multi-species (USFWS-2024 Table 1 has jump
  values for Bull Trout, Pacific Lamprey, etc.); the rule integration
  spec should design for multi-species from day 1.

## Acceptance criteria for promotion to spec

- Nate's call on geometry input source (a / b / c).
- First non-vertical-slot template's `geometry_metadata.json` schema
  decision: does it carry `max_drop_height_m` directly, or per-pool
  drops that the rule aggregates?
- Test fixtures for the new template family.
