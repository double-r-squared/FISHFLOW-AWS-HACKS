# Attraction-flow proportion audit rule

**Status:** deferred.
**Origin:** subtask 55, 2026-05-15.

## What the source says

NMFS-2023 §5.2.2.4 (lines 1904–1931):

> *"Additional attraction flow from the fishway entrance is needed to
> extend the area of intensity of velocity of the outflow (from the
> entrance) to increase fish attraction into the entrance (Clay 1995).
> Attraction flow from the fishway entrance should be between 5% and
> 10% of the fish passage high design flow (Chapter 4). For smaller
> streams, NMFS may conclude that attraction flows up to 100% of
> streamflow may be required."*

Larinier et al. (2002), cited by the same NMFS section: *"a major
cause of poor fishway performance is a lack of adequate attraction
flow."* Bates (1992): at dams, entrance flow must compete with
spillway / powerhouse discharge to be biologically detectable.

Multiple-entrance design adjusts the ratio: a facility with multiple
entrances may use up to 10% of the design flow in total across all
entrances (not per entrance).

## What FishFlow could do

Add a new chamber-level diagnostic rule that audits the fishway
entrance discharge as a fraction of the receiving water's total
streamflow.

Today `user_parameters.discharge_cms` is the fishway flow. FishFlow
has no `total_streamflow_cms` field — there's no input describing the
larger water body the fishway connects to. Adding it enables the
ratio audit.

Schema sketch:

```jsonc
{
  // in user_parameters:
  "total_streamflow_cms": 5.0,
  "discharge_cms": 0.5,  // existing — the fishway entrance flow
  ...
}
```

```jsonc
// in thresholds.json:
{
  "attraction_flow_proportion_min": {
    "rule_kind": "user_parameter_ratio",
    "numerator": "user_parameters.discharge_cms",
    "denominator": "user_parameters.total_streamflow_cms",
    "value_min": 0.05,   // 5% per NMFS §5.2.2.4
    "value_max": 0.10,   // 10% upper guideline
    "small_stream_override": 1.0,  // up to 100% for small streams
    "comparator": "range",
    "source": "NMFS-2023 §5.2.2.4 + Larinier-2002 + Bates-1992",
    "confidence": "high"
  }
}
```

Rule shape: `range` comparator (new dispatcher in `verdict_engine.py`).
Below 5% → fails (insufficient attraction); above 10% → marginal
(may be acceptable per multi-entrance / small-stream language); within
band → passes.

## Why deferred

- **Requires new user input field**: `total_streamflow_cms` doesn't
  exist in any current input.json fixture or BYOM template. Adding a
  new required field is a schema break analogous to subtask 47's
  retired `slot_width_m` / `pool_length_m` (but expanding rather than
  retiring). The schema-validation layer in
  `fishflow/translate/user_parameters_schema.py` would need an update.
- **Decision: load-bearing or diagnostic?** NMFS phrases the 5–10%
  band as a design guideline, not a hard pass/fail. If load-bearing,
  many existing case fixtures (which don't carry `total_streamflow_cms`)
  would fail at load. If diagnostic, the rule surfaces a warning but
  doesn't drive the verdict — closer to the existing `_provisional`
  flag pattern.
- **Multi-entrance + small-stream branches add complexity**: the rule
  needs to know whether the facility has multiple entrances and
  whether it's a "small stream". Both require additional inputs.

## When to revisit

- When the first paid run surfaces a chamber that fails real-world
  fish-passage assessment due to inadequate attraction flow (not
  velocity, not width — proportion to receiving streamflow).
- When the perturbation harness gains a "total flow budget" axis
  (current axes are `discharge_cms` for the fishway only; a future
  sweep could vary fishway-flow vs streamflow ratio).
- When a non-vertical-slot template lands that explicitly carries
  multiple entrances (e.g., Ice Harbor weir-and-orifice). The
  multi-entrance branch needs that template family to be
  exercise-able.

## Related future features

- `docs/future/jet_projection_distance_metric.md` — complementary
  audit at the projection side (jet quality once it exits).
- `docs/future/multi_species_template_expansion.md` — multi-entrance
  facility designs land alongside non-chinook templates.

## Acceptance criteria for promotion to spec

- Decision on load-bearing vs diagnostic from Nate.
- Decision on whether to add `total_streamflow_cms` to the
  base `user_parameters` schema or carry it only on templates that
  consume the rule.
- A locally-archived primary source for the small-stream override
  threshold (currently engineering-convention "up to 100%"; NMFS
  doesn't give a precise small-stream definition).
