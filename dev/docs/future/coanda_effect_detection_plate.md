# Coanda-effect (wall-adhering jet) detection plate

**Status:** deferred.
**Origin:** subtask 55, 2026-05-15 (illustrative example from
  subtask spec §1).

## What the literature says

The **Coanda effect** is the tendency of a fluid jet to attach to a
nearby curved or angled surface rather than continuing along its
original trajectory. In vertical-slot fishways, a slot jet emerging
into an asymmetric pool can adhere to the downstream wall — projecting
the high-velocity stream along a wall surface rather than through the
pool's centerline.

Bell-1991 §34 + NMFS-2023 §5.5.2.1.2 both flag pool-geometry
sensitivity that produces this regime. Specific Coanda-effect citation
in fishway literature is partial — Li et al. (2018) classification of
vertical-slot patterns FP1 / FB2 / FB3 includes wall-adhering
configurations (not locally archived). Hameed-2021 (also not locally
archived) reportedly discusses slot-angle effects that produce
Coanda-like behavior.

The fish-passage consequence: a wall-adhering jet looks like an
attractive flow (high velocity, well-defined edge) at the outlet
patch — passing FishFlow's `outlet_attraction` rule — but
biologically it's a failure mode because:

- The jet's trajectory bypasses the resting pool's interior
- Fish swimming up the jet hit the wall rather than entering the
  pool
- Recirculation behind the wall-adhering jet creates a dead zone in
  the pool body

## What FishFlow could do

Add a Coanda-effect detection plate to the report rendering:

1. **Detector**: trace streamlines from the slot exit; compare each
   streamline's minimum distance to the nearest wall against a
   threshold (e.g., 0.25 × slot_width).
2. **Classify**: if the dominant streamline cluster's mean
   wall-distance stays below threshold for > 0.5 × pool_length
   downstream, flag the chamber as "Coanda-adhering".
3. **Render**: a plate showing the slot jet's streamline path with
   the wall-adhering region highlighted; legend annotation describing
   the failure mode.
4. **Optional verdict-rule integration**: a `chamber_subtype` =
   `coanda_adhering` overlay on the existing `chamber_categorizer`
   (subtask 45). Diagnostic-only initially; could become load-bearing
   if a primary literature source codifies the wall-distance
   threshold.

Schema sketch (categorizer extension):

```jsonc
{
  "chamber_subtype_extensions": {
    "coanda_adhering": {
      "rule_kind": "streamline_wall_distance",
      "wall_distance_max_factor_slot_width": 0.25,
      "persistence_factor_pool_length": 0.5,
      "_diagnostic_only": true,
      "source": "engineering-convention; pending Li-et-al-2018 acquisition"
    }
  }
}
```

## Why deferred

- **No locally-archived primary source** for the wall-distance
  threshold or persistence criterion. Engineering-convention values
  (0.25 × slot_width, 0.5 × pool_length) are reasonable but unverified.
  Acquisition targets: Li et al. (2018) on vertical-slot flow patterns,
  Hameed (2021) on slot angle sensitivity.
- **MVP scope locks subtask 47 + the existing chamber categorizer**.
  Adding a new subtype during MVP risks scope-creep.
- **Streamline tracing is already implemented** in
  `fishflow/render/plates.py` for `velocity_with_streamlines.png`. The
  detector would extend the existing PyVista streamline machinery
  rather than adding a new CFD post-processing primitive — relatively
  low new-code cost. But the rule_kind + categorizer-subtype
  integration is the bigger lift.

## When to revisit

- When a paid run produces a chamber that FishFlow scores
  fish-friendly but the user disputes due to obvious Coanda adhesion
  in the plates.
- When Li et al. (2018) or Hameed (2021) gets acquired and provides
  quantitative thresholds.
- When the perturbation harness sweeps slot offsets / chamfer angles
  that systematically produce Coanda-like geometries (the
  sketch-2.stl chamfered baffle pair is asymmetric per subtask 46
  notes; some Q + slope combinations on that chamber may already be
  Coanda-adhering and we haven't measured).

## Related future features

- `docs/future/jet_projection_distance_metric.md` — a wall-
  adhering jet may project a long distance but be biologically
  useless; the projection-distance metric needs to be paired with the
  wall-distance check to distinguish "good projection" from "Coanda
  failure".
- The "pool aspect ratio (L/W) flow-regime classifier" (Li et al.
  2018 FP1 / FB2 / FB3) is a parallel categorizer that overlaps
  with Coanda detection — both want to identify which flow-pattern
  regime the chamber falls into.

## Acceptance criteria for promotion to spec

- Acquisition of Li et al. (2018) or Hameed (2021) for primary-source
  thresholds.
- A real run demonstrating the failure mode (user dispute or
  systematic sweep that surfaces a Coanda-adhering chamber).
- Decision on diagnostic-only vs verdict-driving severity.
