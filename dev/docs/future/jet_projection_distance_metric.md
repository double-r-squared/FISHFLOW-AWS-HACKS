# Jet projection distance metric

**Status:** deferred.
**Origin:** subtask 55, 2026-05-15.

## What the source says

NMFS-2023 §5.2.2.6 (lines 1972–1976):

> *"In general, the dimensions of the fishway entrance should create a
> compact, strong attraction flow jet that projects out of the entrance
> a significant distance into the tailrace. For identical water
> velocities, attraction jets created by entrances that are small,
> narrow, and deep, or are wide and shallow, do not project as far
> into the tailrace as does a compact entrance."*

The Weaver et al. 1976 laboratory study explicitly tested the
preference effect: chinook + steelhead preferred 3.9-ft-wide entrances
over 1.5-ft-wide at constant 8 ft/s under dark conditions; coho
preferred wider under both lit + dark.

## What FishFlow could do

Today the verdict engine's `outlet_attraction` rule scores:

- `metrics.patches.outlet.attraction_velocity_mps` (jet velocity, p95
  within the strongest band) AT the outlet plane
- `metrics.patches.outlet.attraction_width_m` (cross-channel width of
  the contiguous attraction band) AT the outlet plane

Neither measures **how far downstream** the coherent attraction jet
persists into the tailrace. A 0.5-m-wide 2.5 m/s jet at the outlet
that dissipates within 0.5 m of the entrance is biologically different
from the same jet that projects 5 m into the tailrace — only the
latter offers a long-enough orientation signal for adult salmonids to
home in on (Liao-2007 §3 + Bell-1991 §34 framing).

Proposed implementation:

1. **Extract a tailrace volumetric region downstream of the outlet
   patch** (similar geometry to subtask 43's `_detect_outlet_jet_via_stream`
   but extended into the post-outlet domain).
2. **Detect the jet's coherent core by streamline tracing or velocity-
   threshold connected-component analysis**: at each downstream
   distance d ∈ {0, 0.5 L_chamber, 1.0 L_chamber, 2.0 L_chamber},
   compute the area of cells exceeding the species `outlet_attraction.
   velocity_min_mps` floor.
3. **Define `jet_projection_distance_m` = max d at which the coherent
   jet area is still ≥ X% of the at-outlet width**. X% is the
   biological threshold — engineering convention candidate is 50%
   (jet half-width persisting; analogous to half-power beam-width
   in acoustics).
4. **Add a new patch_attraction sub-criterion**: `projection_min_m`
   alongside `velocity_min_mps` and `width_min_factor_slot_width`.

Schema sketch:

```jsonc
{
  "outlet_attraction": {
    "rule_kind": "patch_attraction_extended",  // new dispatcher
    "patch_name": "outlet",
    "velocity_min_mps": 2.4,
    "width_min_fork_length_factor": 0.30,
    "projection_min_fork_length_factor": 5.0,  // ≥ 5 × fork-length downstream
    ...
  }
}
```

## Why deferred

- **MVP geometry constraint**: FishFlow's BYOM `preprocess_stl`
  pads the fluid domain ±0.5 m beyond the STL in x (CHAMBER_PAD_M /
  PAD_X_M). The tailrace volume needed for downstream projection
  detection is currently only 0.5 m deep — not enough to measure
  realistic jet projection (NMFS prefers a "significant distance"
  which on a 0.85 m fork-length adult chinook is ≥ 5 × FL = 4.25 m).
- **Requires preprocess + mesh refactor**: extending the tailrace
  padding to e.g. 5 m changes blockMesh sizing + snappy locationInMesh
  + outlet boundary placement. Non-trivial chain effect.
- **No primary chinook-specific projection-distance measurement** in
  locally-archived literature; the NMFS language is qualitative ("a
  significant distance"). The biological threshold (X% in step 3
  above) would itself need an engineering-convention vs literature-
  derived decision.

## When to revisit

- After the chamber-optimization arc (subtasks 44–52) reaches its
  next decision point AND the user prioritizes attraction-quality
  metrics beyond at-outlet width / velocity.
- When acquiring Larinier-2002 or Clay-1995 (both cited by NMFS for
  attraction-flow guidance); either may contain a quantitative
  projection-distance criterion.
- If user feedback on a paid run flags the at-outlet measurement as
  diagnostically insufficient (e.g., a chamber passes
  `outlet_attraction` because the jet exists at the outlet but the
  fish-passage outcome is poor due to immediate jet dissipation).

## Related future features

- `docs/future/attraction_flow_ratio_rule.md` — complementary
  audit at the entrance-flow side (input proportion vs streamflow).
- `docs/future/coanda_effect_detection_plate.md` — a wall-adhering
  jet would project far but be biologically unhelpful; detecting
  Coanda adhesion is a related diagnostic.

## Acceptance criteria for promotion to spec

- A locally-archived source codifies a quantitative projection
  threshold for chinook (acquisition target: Larinier-2002 or
  Clay-1995); OR
- A user-supplied design question explicitly references projection
  distance and current FishFlow output is insufficient.
