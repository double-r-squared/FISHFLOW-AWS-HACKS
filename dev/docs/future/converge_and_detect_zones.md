# Converge-and-detect zone identification (future work)

Initial capture; not yet a formal proposal. Status: idea, will discuss
further before scoping into a subtask.

## The idea (Nate's framing, 2026-05-05)

Instead of having zones authored per-mesh (current approach via
`zones.json`) or computed from template defaults / topology heuristics
(the obvious next layers), **let the converged flow field itself define
the zones**. The user provides only the mesh and the inlet/outlet
designations; the pipeline:

1. Runs the solver to convergence (or to a coarse approximation — open
   question, see below)
2. Post-processes the velocity / vorticity / Q-criterion field to detect:
   - **Jets** — regions where vmag exceeds a high percentile (e.g., > p90)
   - **Pockets** — low-velocity regions, optionally with positive Q
     (rotation-dominated, "fish can rest here")
   - **Mixing zones** — elevated TKE
3. Treats those detected features as the zones for verdict scoring

Zones come from the actual physics, not from heuristics about geometry.

## Why this is interesting

- **Adapts to any geometry.** The user is freed from authoring zone
  definitions. BYOM uploads work without per-mesh boilerplate.
- **Self-iteration friendly.** When the user changes geometry, zones
  shift automatically to match where the flow actually goes — no need
  to update zones.json by hand.
- **Generalizes across fishway types.** Vertical-slot, Denil,
  pool-and-weir all have different zone topologies but the same
  flow-feature primitives (jets, pockets, mixing). One detector handles
  all.
- **Self-validating.** Because zones come from the flow, the metrics
  computed on them are inherently meaningful — there's no "did the
  author put the bbox in the right place" risk.

## The "return early" optimization

If the converged (or coarse) solution shows clearly-passing or
clearly-failing physics, the pipeline could short-circuit before the
full Biology / Report stages:

- vmax > 5× burst_swim_max → confidently failing → emit short verdict,
  skip the LLM assess + report steps
- vmax < 0.3× sustained_swim_max → confidently passing → same
- Anything in between → run the full pipeline

Saves money on Sonnet calls when the answer is obvious. Risk: shallow
runs may misjudge marginal cases; need conservative early-return
thresholds.

## Technical questions to resolve before scoping

1. **One pass or two?**
   - **One pass**: solve to full convergence, post-process the field
     to detect zones, re-evaluate the verdict with zones-aware drivers.
     Cheaper (1 solver run); detection on the final field is most
     accurate; less complex pipeline.
   - **Two passes**: solve coarsely first, detect zones, re-solve at
     full resolution informed by the coarse zones (e.g., AMR or
     refinement near features). More expensive (2 solver runs);
     potentially more accurate; matches the "shallow run for early
     return" idea naturally.
   - Lean: **one pass** is probably right for MVP. The detection
     accuracy on a fully-converged field is good enough; two-pass adds
     significant pipeline complexity for marginal gain.

2. **What detectors do we use?**
   - **Jet detection**: cells with vmag > some percentile threshold,
     connected via PyVista's `.connectivity()`. Largest cluster = main
     jet; smaller clusters = secondary jets.
   - **Pocket detection**: cells with vmag < some low percentile AND Q
     positive (vortex-dominated rest zones). Connected components.
   - **Mixing detection**: cells with TKE > threshold, connected.
   - All three use the same primitive: scalar threshold + connectivity.
     Already implemented in the metric extractor for the Phase A
     largest-cluster centroid; would extend to multiple clusters of
     varied threshold types.

3. **How do detected zones map to canonical zone names?**
   - Auto-detected jets near outlet → `entrance` (attraction context)
   - Auto-detected pockets in the channel body → `pool_body` (rest)
   - Auto-detected jets in slot regions → `slot`
   - The mapping rules need to know about flow direction and
     geometry — probably done by combining detector output with mesh
     boundary patch positions (`outlet` patch identifies downstream
     direction).

4. **What if detection produces no zones?**
   - "Inlet/outlet are too gentle to identify a jet" → fall back to
     template defaults? Or surface "design is too gentle for adult
     attraction" as a verdict signal?
   - "No clear pocket region" → similarly, surface "design has no
     resting zone" as a verdict signal?
   - Detection failure could itself be diagnostic.

5. **Threshold robustness.**
   - Detection thresholds (e.g., "jet = vmag > p90") need to be robust
     across geometries. Adaptive thresholds (e.g., based on vmean
     normalized to inlet velocity) probably better than fixed.

## Where this fits in the architecture

Layered approach (zone definitions, ordered by priority):

1. **Per-mesh `zones.json` override** — explicit author intent, always
   wins. (Current approach, subtask 08.)
2. **Template-level defaults from `geometry_metadata.json`** — formula-
   based for canonical fishway types. (Future subtask, ~half-day work.)
3. **Topology-detection from mesh** — read patches + baffle positions
   to derive zones automatically for canonical layouts. (Future
   subtask, medium effort.)
4. **Converge-and-detect from physics** — this idea. Runs after the
   solver, uses flow features to define zones. The most general,
   handles novel geometries. (Future subtask, larger effort.)

Layers 1-3 are all geometry-based. Layer 4 is physics-based.
Each layer falls back to the next when the higher one isn't
applicable. The current zones.json schema (canonical names like
`entrance`, `pool_body`, `slot`) is the stable interface — every layer
produces the same shape.

## Self-iteration enablement

The "user can be more liberal with designs" framing matters. With
converge-and-detect:

- User changes baffle position
- Pipeline auto-redetects zones (no zones.json update needed)
- Verdict reflects the new flow distribution
- User iterates fast

This is the architectural enabler for the self-iteration test pattern
the user proposed (take Sonnet's recommendations → modify the design →
re-run). Without auto-detected zones, every design change requires a
zones.json update; with auto-detection, the design and zones stay in
sync automatically.

## Pre-conditions before implementing

Before scoping a subtask for converge-and-detect:

- [ ] User-defined zones (subtask 08) lands and gets used in real runs
      so we have a baseline for what "good zones" look like
- [ ] Phase A spatial-stat machinery (centroid + cluster connectivity)
      proven robust across our existing meshes
- [ ] At least one BYOM-flavored test (a non-canonical geometry) to
      confirm the auto-detection generalizes — could be a
      subtle deviation from the standard vertical_slot, like an offset
      baffle or curved pool wall
- [ ] Decision on "one pass or two" (probably one)

## Risks and unknowns

- **Detection brittleness on coarse meshes.** If we ever do early-return
  on shallow runs, detection may misidentify zones because the flow
  isn't fully developed. Need to validate that converged-mesh detection
  matches expectations before trusting shallow-mesh detection.
- **Fishway types we don't model yet.** Detection rules tuned to
  vertical-slot may not work for Denil or pool-and-weir without
  per-type adjustments. The architectural promise of "one detector
  handles all" needs to be validated when we add a second template.
- **Zone name semantics.** Currently `entrance` and `pool_body` are
  canonical. If detection produces multiple jets, do we have
  `entrance_1`, `entrance_2`, or pick one and discard the others? The
  rules table needs a clear policy.
- **Verdict dependence on detection thresholds.** A run's verdict
  could shift if we tune the "jet detection threshold" from p90 to p85.
  Sensitivity analysis needed before declaring detection production-
  ready.

## Extension — diagnostic / early-termination for expensive runs (3D, multiphase)

Nate's follow-up question (2026-05-05): when 3D simulations take 1-2 hours
(or multiphase takes overnight), running to full convergence on a clearly-
failing design wastes meaningful compute. Could we detect mid-run that a
design is doomed and terminate early?

**What's detectable mid-run, by simulation type:**

- **Steady-state RANS (current and 3D)** — the velocity field's *shape*
  stabilizes within ~50-100 iterations (boundary-layer detail still
  developing); magnitudes within ~200-300. Zone-aware checks could fire
  at iteration ~200:
  - "no rest pocket detectable" → no low-velocity connected cluster of
    sufficient size → design has no resting zone, terminate
  - "slot velocity already exceeds 5× burst threshold" → never recoverable,
    terminate
  - "residuals stalled, flow appears unstable" → likely indicates a mesh /
    geometry problem; surface for review rather than verdict
- **Transient (LES, multiphase)** — harder. Mid-run snapshots are
  inherently misleading. Time-window averages over ~5-10 cycles needed
  before zone detection is meaningful.
- **Coupled multiphysics** — even harder. Defer.

**Minimum viable diagnostic:**

For 3D RANS specifically:
1. Solver runs for 200 iterations
2. Pause; run zone detection on partial solution
3. Apply early-termination criteria:
   - Clear failure (no rest pocket, slot too fast) → terminate, emit
     short verdict
   - Clear pass (rest pocket exists, slot below threshold) → terminate,
     run full convergence anyway for the audit trail
   - Marginal → continue to full convergence
4. If continuing, finish to convergence and run full pipeline

The terminate-early on clear failure is the actual cost saver — we spend
~10-15% of total compute on a clear-failure detection pass, then save
the remaining 85-90% of cost. For a 2-hour run, that's saving 1.5 hours
per failing design.

**For 2D MVP, this isn't worth doing.** Our 2D runs are ~3 minutes total.
Diagnostic-then-decide adds pipeline complexity for marginal savings.
Becomes valuable when each run is 30+ minutes.

**Coupling to converge-and-detect:**

Same detection primitives (zone identification from flow features) power
both the auto-zone work and the early-termination diagnostic. If we
build converge-and-detect for full runs, the same detector can run
mid-iteration on partial fields. One module, two use cases.

**Open question:** how robust is detection on a partially-converged 3D
field? May need empirical study — run several known-good and
known-failing 3D cases, check whether the iteration-200 verdict matches
the iteration-3000 verdict. If they agree consistently, early termination
is safe.

## Refinement — inlet/outlet as deterministic anchors (Nate, 2026-05-05)

The detection problem is much smaller than "identify zones from scratch."
Inlet and outlet are explicitly named patches in `constant/polyMesh/boundary`
(or detectable as patches of type `patch` on opposite ends of the domain).
Reading them is purely deterministic — no flow field needed, no LLM
involvement.

So the auto-detection reduces to: given inlet at x_min and outlet at
x_max, identify the functional regions in between using the converged
flow field. That's a much narrower problem:

- **`entrance`** — N% of the domain immediately adjacent to the outlet
  patch. Adult attraction-flow target. Could be a fixed N (e.g., 17%) or
  scaled to "downstream-most contiguous high-velocity region near outlet."
- **`pool_body`** — connected low-velocity clusters in the channel
  interior, away from inlet jet (post-inlet developing region) and
  away from outlet acceleration. Detected via PyVista connectivity on
  cells with vmag < threshold.
- **`slot`** — connected high-vorticity / high-velocity clusters in the
  pool interior (between inlet and outlet, NOT in the entrance region).

The connection between auto-detected zones and the canonical names
(`entrance`, `pool_body`, `slot`) is rule-based: detected clusters get
mapped to canonical names by their spatial relationship to the
inlet/outlet anchors. No LLM needed for this mapping; it's a deterministic
rule set.

## Verification + biological-feedback slates (Nate, 2026-05-05)

Two new render plates that pair naturally with the auto-detection work,
but are **independently useful with user-defined zones too**:

### Slate A — Zone Verification Slate

Top-down rendering of the domain showing:
- Mesh outline + patch boundaries (walls, baffles)
- Auto-detected (or user-defined) zones overlaid as semi-transparent
  colored regions
- Each zone labeled by name (`entrance`, `pool_body`, `slot`, ...)
- Flow direction arrow

Purpose: the human-in-the-loop verification step before the verdict
goes to a biologist. Without this, auto-detection is opaque ("trust the
algorithm"); with it, the engineer can see zones at a glance and catch
obvious mistakes before they affect the verdict. Equally useful with
hand-authored `zones.json` — visual confirmation that the bbox numbers
the author wrote actually correspond to the regions they intended.

### Slate B — Fish-Compatibility Colormap

Same flow field, but cells colored by **biological compatibility**
relative to the species/life_stage being assessed:
- Compatibility per cell: piecewise function over the species' velocity
  thresholds — green when V is well below `sustained_swim_max`, yellow
  when V is within 20% of any deciding threshold, red when V exceeds
- Colormap: green → yellow → red gradient with deciding-threshold
  contour lines drawn on top
- One plate per species/life_stage of interest — same simulation, multiple
  views

Purpose: directly visualizes "where would this fish struggle?" Actionable
for design iteration. Side-by-side juvenile + adult plates reveal which
parts of the design are tight for which life-stage, focusing the next
design change. The biological calibration lives in the colormap function;
the colormap function lives in `fishflow/render/plates.py` (or a new
species-aware sibling module).

### Decoupling from zone source

Both slates render against `zones.json` and the converged VTK. They
don't care whether zones came from user authoring, template defaults,
topology detection, or converge-and-detect. Build them once against the
current user-defined-zones architecture and they keep working as the
zone-source layer evolves.

### Downstream consumers — Slate A container/terminal classification (subtask 15, 2026-05-06)

`render_zone_overlay` now classifies each declared zone as *container* (its
bbox strictly contains at least one other declared zone's bbox) or *terminal*
(no contained zones). Containers render outline-only with the label placed
above the bbox top edge; terminal zones render filled translucent as before.
Detection is pure 2D bbox geometry (`_classify_zones`) — z is ignored, in line
with Slate A's z-averaged top-down view. **This logic is bbox-only and zone-
source agnostic**: hand-authored zones, template defaults, topology-detected
zones, and converge-and-detect output all flow through the same classifier.
When auto-detected entrance/pool zones land, no Slate A code change is needed
to keep the visual hierarchy readable. Limitation: partial overlap (zones that
overlap but neither strictly contains the other) renders both as terminal —
engineers see the overlap visually as stacked translucent fills. If
auto-detection produces partial-overlap clusters and the visual mush returns,
a future iteration could add a "majority overlap" relaxation (e.g.,
≥80 % area-of-A inside B → treat B as A's container).

### Downstream consumers — Slate B (subtask 12, 2026-05-05)

The adult `attraction_flow_min` penalty in `render_fish_compatibility`
(Slate B) is now zone-aware: cells with `V < attraction_min` are capped
to score 0.5 (yellow) **only inside the `entrance` zone bbox** when
`zones.json` declares one. Outside the entrance the cells render at
their unpenalized base score, matching the engineering reality that low
velocity in the pool body is desired for resting. Today the entrance
bbox is hand-authored in each mesh's `zones.json`; once converge-and-
detect lands, the auto-detected entrance polygon plugs into the same
code path (via `_apply_attraction_penalty(..., zones_json_path=...)`)
with no API changes — replace the bbox with the auto-zone source. When
no entrance zone is declared, the function falls back to global
penalty application with a greppable warning so future-Nate notices the
config gap rather than silently mis-rendering.

### Downstream consumers — Slate C (subtask 11, 2026-05-05)

The `driver_failures.png` plate (Slate C) lands as a sibling to A/B and
overlays the cells driving each spatially-localizable failed verdict
rule, distinct hue per driver. It currently uses the driver's
`metric_field` for color assignment and a free-text legend. **Once auto-
detected zones land**, Slate C should:

- Use the auto-zone name in the legend text when a failing cluster falls
  inside a known zone (e.g., `"slot 2 — velocity_magnitude: V > 0.46 m/s (p95)"`).
- Optionally split a single rule's mask into per-zone components if the
  cluster spans multiple zones (e.g., a slot-jet that bleeds into a
  pool body).
- Adopt zone-aware entrance-only treatment of the adult attraction-flow
  rule (currently skipped as aggregate-only since it's mean-vs-zone, not
  per-cell). Once converge-and-detect identifies the entrance polygon,
  the attraction-flow violation can be drawn as a hatched outline rather
  than skipped.

These are layering improvements on top of the current binary-mask
implementation — the per-cell mask helper (`_failing_cells_mask`) and
color palette (`_DRIVER_FAILURE_COLORS`) already live in
`fishflow/render/plates.py` and are intentionally simple so the auto-
zone work doesn't have to refactor them.

### Implementation notes

- Slate A is plain matplotlib over the existing `preview_mesh.py` style
  + reading zones.json. ~1-2 hours of work.
- Slate B extends `fishflow/render/plates.py` with a species-aware
  compatibility colormap. Reads species thresholds from
  `knowledge/species/<species>/<life_stage>/thresholds.json`. ~2-3 hours
  of work including the threshold-piecewise function.
- Both plates get embedded in the PDF report via the existing builder
  catalog (already iterates plates dynamically — no template change
  needed; same pattern as the quiver plate addition).
- Could be built BEFORE converge-and-detect lands — they're useful with
  today's user-defined zones too, and they'd then give us the QA layer
  that converge-and-detect needs once it does land.

## Sequencing

The closed-loop iteration story:

1. **Slate A + Slate B with user-defined zones** (1 generalist subtask, ~3-5 hours, no paid runs). Engineer authors design + zones.json; pipeline runs; engineer sees zone overlays + biological-compatibility colors before verdict propagates. Already useful even without auto-detection.

2. **Inlet/outlet anchored topology detection** (next layer up). Replaces hand-authored bbox-only zones with auto-detected zones using the inlet/outlet as anchors + converged flow features. zones.json becomes optional. Slates A + B continue to work without change.

3. **Convergence-aware early termination** (3D-era optimization). Detection runs at iteration ~200 to short-circuit clearly-failing or clearly-passing designs before the full solver run completes. Saves compute on expensive runs.

The slates are the natural starting point because they yield value
immediately AND become the verification layer that subsequent
auto-detection work needs anyway.

## Status: discussion, not yet a subtask

Will discuss further with Nate. Once architectural questions are
resolved, this becomes a proper subtask spec. Not blocking any current
work; the user-defined-zones approach (subtask 08) is the right
foundation regardless of whether we eventually layer auto-detection on
top.
