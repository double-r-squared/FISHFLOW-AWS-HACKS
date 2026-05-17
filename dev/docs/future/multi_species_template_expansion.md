# Multi-species template + threshold expansion

**Status:** deferred.
**Origin:** subtask 55, 2026-05-15.

## What the sources say

USFWS-2024 *Passage Guidelines for Select Native Fishes of the
Pacific Northwest* dedicates the bulk of its content to **non-chinook**
species:

- **Bull Trout** (lines 405–797): migratory adults 300–600+ mm; jump
  heights 0.6–2.4 m anecdotal; critical velocities 0.48 m/s (juv) –
  0.74 m/s (adult). Engineering preference for both upstream AND
  downstream passage (year-round migration). Different from
  semelparous salmon (one-way upstream).
- **Pacific Lamprey** (lines 798–1100+): minimal velocity 0.13–0.46
  m/s (USFWS-2024 Table 2, LTW 2022a); body morphology + suction-disk
  attachment means different geometric design surface (need wetted
  crevices for resting, not pools).
- **White Sturgeon**: requires deeper resting habitats than salmonids;
  poor jumpers; benthic orientation.
- **Small-bodied native fishes (< 150 mm)** (Warner Sucker, Shortnose
  Sucker, Lost River Sucker, Hutton Tui Chub, Lahontan Cutthroat
  Trout): often missed by engineered fishways designed for adult
  salmonids; key prey + mussel-host species.

NMFS-2023 §5.5.2 enumerates the five canonical engineered styles:

- **Vertical slot ladder** (§5.5.2.1) — current MVP
- **Pool and weir** (§5.5.2.2) — simplest; constant flow per pool
- **Weir and orifice / Ice Harbor** (§5.5.2.3) — combines weir +
  submerged orifice
- **Denil baffled** (§5.5.2.4) — high-velocity continuous corridor
- **Natural fishway / step-and-pool** (§5.5.2.5) — preferred per
  USFWS-2024 hierarchy

## What FishFlow could do

Multi-species support spans three semi-independent axes:

### Axis A — New species under existing vertical-slot template

Adding e.g. **steelhead** or **coho** to `knowledge/species/<species>/`
is purely a biology-content lift:

1. Author `species_info.md` per the chinook pattern.
2. Author `adult/thresholds.json` + `juvenile/thresholds.json` with
   the same rule_kind shapes (sustained_swim_max, burst_swim_max,
   ucrit, pocket_count_minimum, outlet_attraction, depth/drop/
   turbulence thresholds).
3. Author `design_guidance.md` per life-stage.
4. Pacific lamprey is a special case — the existing thresholds shape
   (sustained / burst / ucrit) doesn't fit a non-swimming-mode-fish
   (lamprey attaches + climbs); see Axis C.

### Axis B — New geometry templates

Adding e.g. **pool_and_weir** template:

1. Author `knowledge/templates/pool_and_weir/`:
   - `geometry_metadata.json` with new parameters (per-pool drop,
     weir crest dimensions, flow-regime preference).
   - `geometric_descriptors.json` for the bundled mesh (analogous to
     subtask 47's vertical_slot template handoff).
   - `flow_characteristics.md`, `common_failure_modes.md`,
     `prompts/case_generation_prompt.md`.
2. BYOM `preprocess_stl` may need a new topology branch for the
   pool-and-weir geometry's plunging-flow domain.
3. New verdict rule_kinds become biologically meaningful:
   `jump_height` (per `docs/future/jump_height_rule_integration.md`),
   `flow_regime` (per `docs/future/streaming_vs_plunging_flow_classifier.md`).

### Axis C — Non-swimming-mode species (Pacific lamprey, suction attachment)

Lamprey passes barriers via suction attachment + climbing, not
sustained swimming. Designing for lamprey:

- New rule_kinds entirely (suction-attachment surface availability,
  velocity-band detection at specific elevations for the climbing
  phase).
- Geometric features the existing slot-detection algorithm doesn't
  measure (rough surfaces, wetted-edge availability).
- Likely requires a separate template family ("lamprey ramp" or
  similar) rather than overloading vertical-slot.

## Why deferred

- **MVP scope is locked**: chinook on vertical-slot only (per
  `memory/project_mvp_scope.md`). Multi-species support is a v2
  feature.
- **Axis A is the cheapest** — biology-content-only — but still
  requires a biology drafter doing the same comprehensive
  literature pass subtask 54 did for chinook, for each new species.
- **Axes B + C require architectural changes**: new template
  families, new rule_kinds, new BYOM topology branches. Should be
  coordinated with the perturbation harness expansion (new geometry
  axes for the new templates).

## When to revisit

- After the chamber-optimization arc (subtasks 44–52) reaches its
  next decision point AND v1 chinook passage assessment is shipping.
- When the user explicitly requests another species (steelhead is the
  most-likely candidate — same salmonid taxonomy, can mostly reuse
  the chinook biology shape with literature-driven value substitutions).
- When a customer use-case explicitly requires multi-species design
  (e.g., a real dam permit needs simultaneous chinook + steelhead +
  Pacific lamprey passage assessment).

## Acceptance criteria for promotion to spec

- Decision on which species to add (steelhead is lowest-effort;
  Pacific lamprey is highest-impact for PNW regulatory work).
- Decision on which template to add (pool_and_weir is most-cited;
  Denil is most-distinct hydraulically).
- Subtask split: biology drafting (per-species thresholds) vs
  generalist (template + rule_kind infrastructure) — both are needed
  in parallel.

## Related future features

- `docs/future/jump_height_rule_integration.md` — load-bearing on
  pool-and-weir templates (Axis B).
- `docs/future/streaming_vs_plunging_flow_classifier.md` —
  load-bearing on pool-and-weir + weir-and-orifice (Axis B).
- `docs/future/attraction_flow_ratio_rule.md` — entrance-flow
  audit applies to all template families.
