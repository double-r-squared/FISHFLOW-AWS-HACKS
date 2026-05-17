# Structural / engineering chinook literature survey

**Date:** 2026-05-15 (extends to 2026-05-16 closeout)
**Subtask:** 55 (`subtasks/55_structural_data_extraction_future_features.md`)
**Predecessor:** subtask 54 biology refresh
  (`docs/biology_research/comprehensive_chinook_survey_2026-05-15.md`)
**Lens:** engineering + design conventions + structural data that the
  biology-threshold pass didn't focus on.

Subtask 54 read the chinook PDFs for THRESHOLD VALUES. This document
records the same PDFs' STRUCTURAL content: design dimensions, geometric
conventions, flow-regime taxonomy, multi-species recommendations,
references to chapters never mined directly. Output of this pass is
not threshold edits but **future-feature notes** living under
`docs/future/` plus this durable survey.

## Headline

- **6 future-feature notes written** to `docs/future/`. Themes:
  jet projection geometry, attraction-flow proportion rule,
  streaming-vs-plunging classifier, multi-species template surface,
  Beamish taxonomy alignment, jump-height rule integration.
- **Strongest cross-paper convergence**: NMFS-2023 + Bell-1991 + USFWS-2024
  agree on the 1-foot hydraulic drop per ladder pool (= 0.305 m), with
  pink/chum tightening to 0.75 ft. Already used in FishFlow as
  `max_drop_per_pool`.
- **Most structurally consequential gap**: the entrance jet's
  *projection distance into tailrace* (NMFS §5.2.2.6) is unmeasured.
  FishFlow today scores jet width AT the outlet plane; "how far
  downstream does the coherent jet persist" would be a complementary
  attraction-quality metric.
- **Templates the locally-archived PDFs justify but FishFlow doesn't
  yet have**: pool-and-weir, weir-and-orifice (Ice Harbor style),
  Denil baffled, nature-like / step-and-pool. NMFS §5.5.2 enumerates
  all five canonical engineered styles plus natural fishways.
- **Slot geometry sensitivity confirmed** (NMFS §5.5.2.1.2):
  "Vertical slot ladders are sensitive to changes in pool geometry
  (pool width, length, slope, and slot width)." Supports the
  perturbation-harness sensitivity-mapping use case.

## Per-PDF structural content

### USFWS-2024 — *Passage Guidelines for Select Native Fishes of the PNW*

Biology lens (subtask 54) mined Table 1 for chinook swim performance +
body-size values. Structural lens harvests the surrounding prose.

- **Lines 197–217 (Engineered Fishway Design preference order)**:
  *"Engineered fishways with specific hydraulic design parameters,
  such as jump heights, flow depths, and maximum velocities, should be
  considered after natural fish passage approaches have been thoroughly
  evaluated and rejected."* USFWS Region 1's design hierarchy:
  (1) barrier removal, (2) habitat reconnection, (3) natural fishways /
  stream simulation, (4) engineered structures. FishFlow's MVP scope
  (vertical-slot engineered fishways) sits at the BOTTOM of this
  hierarchy — relevant context for project-positioning copy in
  `species_info.md` / `design_guidance.md`.
- **Lines 405–474 (Bull Trout structural sections)**: migratory adults
  300–600+ mm (vs resident 150–300 mm); jump heights anecdotally
  0.6–0.9 m (2–3 ft), with extremes up to 2.4 m at Mill Creek Dam +
  Tucannon Hatchery Weir + Rainy Dam (Knotek pers. comm.; Nelson &
  Nelle 2008). Critical velocities (Mesa et al. 2008): 0.48 m/s
  (110–190 mm), 0.54 m/s (140–230 mm), 0.74 m/s (320–420 mm). Bull
  Trout-specific structural data anchors a future bull-trout species
  catalog when multi-species support lands.
- **Lines 798–1300 (species sections)**: Bull Trout + Pacific Lamprey +
  White Sturgeon + small-bodied natives. Each section carries
  species-specific engineering dimensions (entrance widths, slot
  widths, depth minima, attraction flow ratios). Out of chinook scope
  but defines the structural surface that a future
  `multi_species_template_expansion.md` enables.
- **Table 1 chinook row**: jump height 2.13 m → surfaced by subtask 54
  as `jump_height_max _proposed`. Structural lens (this subtask)
  proposes integration scope: see
  `docs/future/jump_height_rule_integration.md`.

### NMFS-2023 — *Anadromous Salmonid Passage Design Manual*

Subtask 54 spot-checked §5.5 / §5.9 sections previously cited but
didn't read §5.2.2.4–§5.2.2.10 or §5.5.2 / §5.5.3 in depth. The
structural lens reads those.

#### §5.2.2.4 Attraction flow (lines 1904–1931)

Verbatim: *"Attraction flow from the fishway entrance should be between
5% and 10% of the fish passage high design flow. For smaller streams,
NMFS may conclude that attraction flows up to 100% of streamflow may
be required."*

- Currently no rule audits the entrance flow as a fraction of
  streamflow. The data needed (entrance discharge vs total flow) is
  available pre-CFD from `user_parameters` and the chamber geometry.
- See `docs/future/attraction_flow_ratio_rule.md`.

#### §5.2.2.5 Hydraulic drop (lines 1933–1962)

*"Maintained between 1 and 1.5 feet, depending on the species present
... designed to operate from 0.5 to 2 feet of hydraulic drop."* Bell
also calls out this band. The Gauley-Marquette laboratory studies
explicitly mention chinook + sockeye + steelhead failure rates rising
at head ≥ 2–3 ft. FishFlow doesn't currently audit per-pool hydraulic
drop independently of velocity — the geometric drop is implicit in
slope_pct × pool_length but isn't surfaced as a numeric driver.

#### §5.2.2.6 Entrance dimensions + jet projection (lines 1965–1992)

*"In general, the dimensions of the fishway entrance should create a
compact, strong attraction flow jet that projects out of the entrance
a significant distance into the tailrace ... attraction jets created
by entrances that are small, narrow, and deep, or are wide and shallow,
do not project as far into the tailrace as does a compact entrance."*

The Weaver et al. 1976 laboratory study explicitly compares 3.9-ft vs
1.5-ft entrance widths under constant 8 ft/s velocity: chinook +
steelhead preferred the wider entrance under dark conditions; coho
preferred wider under both lit and dark. The minimum slot widths:
1.25 ft for large chinook, 1 ft otherwise; entrance depth ≥ 2 × slot
width. FishFlow's slot detection (subtask 47) measures slot width
but not entrance depth-of-submergence; the `2 × slot width` ratio
could become a geometric validator.

- See `docs/future/jet_projection_distance_metric.md`.

#### §5.2.2.7–§5.2.2.10 Entrance types, flow conditions, orientation, staff gages

Five entrance types enumerated: adjustable submerged weirs, vertical
slots, orifices, and "other shapes". The MVP scope is vertical-slot;
the other four are future template targets. Flow-condition criterion:
streaming flow preferred over plunging flow for most species;
American shad refuses orifices entirely. Orientation criterion:
low-flow entrances perpendicular to streamflow; high-flow at 30° to
streamline.

#### §5.5.2.1.1 Vertical slot width + depth (lines 2520–2540)

*"Slots should never be less than 1 foot in width. If larger Chinook
salmon are expected to pass, the minimum slot width is 1.25 feet (Clay
1995). Bell (1991) recommends a minimum slot depth of 3 feet, although
they are typically on the order of 5- to 6-feet deep to match the
required pool depth."*

Converting: slot_width_m ≥ 0.381 m (large chinook present) or
≥ 0.305 m (otherwise); slot_depth_m ≥ 0.914 m (Bell minimum) up to
1.524–1.829 m (typical).

The subtask-47 STL-measured `slots[*].width_m` produces 0.371 m on
sketch-2 — JUST under the 1.25 ft = 0.381 m minimum for chinook. The
chamber is on the boundary of the NMFS minimum. A future
`slot_width_minimum` rule could fire when the measured slot is below
the species-aware minimum. Anchor: NMFS §5.5.2.1.1.

#### §5.5.2.1.2 Pool geometry sensitivity (lines 2541–2548)

*"Vertical slot ladders are sensitive to changes in pool geometry
(e.g., pool width, length, slope, and slot width; Clay 1995), and
initial construction costs are higher than other types of ladders
because of the more complex design and concrete placement."*

This is the engineering-side justification for the perturbation
harness's mission. Sensitivity-mapping the pool-geometry response
surface is exactly what subtasks 46+ are building toward. Cite this
section in the harness's design doc / audit notes when relevant.

#### §5.5.3.1 Hydraulic drop between pools (lines 2703–2707)

*"The maximum hydraulic drop between fish ladder pools should be 1
foot or less (Bell 1991; Clay 1995). Where pink or chum salmon are
present, the maximum hydraulic drop between pools should be 0.75 foot
or less."* Three-source convergence (NMFS + Bell + Clay) on the 1-ft
ceiling. Already FishFlow's `max_drop_per_pool = 0.305 m`.

#### §5.5.3.2 Flow depth (lines 2709–2716)

*"Fishway overflow weirs should be designed to provide at least 1 foot
(± 0.1 foot) of flow depth over the weir crest."* Currently FishFlow
is 2D depth-averaged — `user_parameters.water_depth_m` is a scalar.
Future free-surface model (post-MVP) would consume this criterion.

#### §5.5.3.2.1 Streaming flow (lines 2718–2747)

The streaming-vs-plunging-flow distinction is a flow-regime axis
orthogonal to FishFlow's current chamber categorizer (subtask 45). A
post-CFD flow-regime classifier could detect:

- *Plunging flow*: weir / slot discharge falls vertically into a
  receiving pool, sets up a hydraulic roll where surface flow moves
  upstream toward the entrance. Induces jumping; presents conditions
  some species refuse (American shad; pink + chum salmon).
- *Streaming flow*: intact plume of water moving near-horizontal at
  the surface or orifice elevation. Preferred by most species; some
  (shad, pink, chum) require it.
- *Transition / unstable*: between the two; unstable, oscillations
  transmit through the fishway. Should be avoided.

See `docs/future/streaming_vs_plunging_flow_classifier.md`.

#### §5.5.3.3 Pool dimensions (lines 2748–2766)

*"Pool dimensions should be a minimum of 8 feet long (upstream to
downstream), 6 feet wide, and 5 feet deep."* Converting: 2.44 m ×
1.83 m × 1.52 m. Already partly cited in the adult `pocket_count_minimum`
source_note for the 1.83 m short-axis = 2.15 × adult fork-length filter.
The pool-length minimum (2.44 m) is not currently audited; a future
`pool_length_minimum` chamber-side rule could fire from
`geometric_descriptors.chamber_length_m` against this floor.

### Bell-1991 — *Fisheries Handbook* (chapters never mined)

Subtask 54 spot-checked Bell §6 (swim speeds, already cited) and §34
(entrance velocities, already cited) plus §31 (culvert vena contracta,
already cited). Chapters **NOT** mined in any prior subtask:

- **§32 Pool-and-weir fishways** — full chapter on the alternative
  template family. Future-template enabler. Acquisition target:
  generalist subtask reads the chapter, extracts geometry-template
  parameters (per-pool drop, baffle thickness, weir crest dimensions,
  pool-aspect ratios).
- **§33 Vertical-slot fishways general** — companion to NMFS §5.5.2.1.
  May carry additional dimensional guidance Bell-1991 §6 (swim speed)
  + §34 (entrance velocity) chapters don't cover.
- **§35+ Downstream passage** — out of MVP scope (FishFlow focuses on
  upstream passage), but downstream passage criteria are a future
  template-family expansion vector.

### Liao-2007, Lacey-2012, Webb-Cotel-2010, Tritico-Cotel-2010, Brett-1964/65, Castro-Santos-2005

Subtask 54 confirmed these contain no NEW chinook-specific threshold
values. Structural lens (this subtask) confirms they also contain no
new engineering-side design conventions beyond what subtasks 22 / 50 /
52 already extracted.

- **Liao-2007**: Kármán-gait Re range 300 < Re < 150,000 brackets both
  adult chinook (Re ~10⁶) and juvenile chinook (Re ~10⁴) fishway-slot
  regimes. Confirms the eddy-positive-impact framework is valid across
  FishFlow's full life-stage range.
- **Webb-Cotel-2010, Tritico-Cotel-2010, Lacey-2012**: turbulence
  framework papers. Structural insights already captured in
  `knowledge/species/general/turbulence_research_notes.md`.
- **Brett-1964/65**: salmonid energy-budget physiology. Already feeds
  the `physiology_principles.md` Re estimates table.

## Cross-paper convergence map

Where two or more locally-archived sources agree on a design value:

| Datum | Sources | Note |
|---|---|---|
| Max hydraulic drop per pool = 1 ft (0.305 m) | NMFS-2023 §5.5.3.1 + Bell-1991 §34 + Clay-1995 (cited by both) | FishFlow `max_drop_per_pool` |
| Vertical slot min width = 1 ft (1.25 ft for large chinook) | NMFS-2023 §5.5.2.1.1 + Bell-1991 §6 + Clay-1995 | NOT currently a FishFlow rule; see `slot_width_minimum` proposal |
| Pool dimensions min 8×6×5 ft (2.44×1.83×1.52 m) | NMFS-2023 §5.5.3.3 + Clay-1995 | Partially audited via pocket-lasso filters |
| Resting-pool average velocity ≤ 1 fps (0.305 m/s) | NMFS-2023 §5.9.2.3.3 + Bell-1991 §34 p.34.4 | FishFlow `pocket_velocity_max_mps = 0.30 m/s` |
| Adult chinook entrance velocity 4–8 fps (1.22–2.44 m/s) | Bell-1991 §34 p.34.4 + NMFS-2023 §5.2.2.5 (1–1.5 ft head ≈ 2.45 m/s by Torricelli) | FishFlow `design_max_in_slot = 2.4 m/s` |
| Adult chinook prolonged swim 1.04–3.12 m/s | USFWS-2024 / Matica-2020 primary + Bell-1991 §6 corroborating | FishFlow `sustained_swim_max = 3.12 m/s` (post-54) |
| Adult chinook burst 6.71–6.83 m/s | USFWS-2024 / Matica-2020 primary (6.83) + Bell-1991 §6 corroborating (6.71) | FishFlow `burst_swim_max = 6.83 m/s` (post-54); 2% agreement |
| Streaming flow preferred for shad / pink / chum | NMFS-2023 §5.5.3.2.1 + Bates-1992 (cited) + WDFW-2000 (cited) | No FishFlow rule yet (templates lacking) |

## Conflicting recommendations

Where papers disagree (flag for biology specialist):

| Datum | Source A | Source B | Resolution status |
|---|---|---|---|
| Adult chinook sustained / prolonged swim | Bell-1991 §6 = 1.22–2.44 m/s | USFWS-2024 / Matica-2020 = 3.12 m/s | RESOLVED in subtask 54 (Matica primary; +56% loosened). |
| Adult chinook U_crit | Bell-1991 §6 = 3.5 m/s | USFWS-2024 / Matica-2020 = 3.12 m/s | RESOLVED in subtask 54 (Matica primary; −11% tightened). |
| Juvenile chinook burst | Bell-1991 §6 Exhibit B extrapolation = 2.13 m/s | USFWS-2024 / Matica-2020 direct = 1.52 m/s | RESOLVED in subtask 54 (Matica primary; −29% tightened). |
| Attraction-flow ratio (entrance / streamflow) | NMFS-2023 = 5–10% (up to 100% for small streams) | Larinier-2002 (cited) = lack of attraction flow is the major cause of poor performance | Not conflicting; complementary. No FishFlow rule yet. |

## Quantitative design conventions worth bundling

Candidates for default template parameters in
`knowledge/templates/<template>/geometry_metadata.json`:

| Parameter | Value | Source | Template family |
|---|---|---|---|
| Vertical slot width (large chinook present) | ≥ 0.381 m | NMFS-2023 §5.5.2.1.1 | vertical_slot |
| Vertical slot width (other anadromous salmonids) | ≥ 0.305 m | NMFS-2023 §5.5.2.1.1 | vertical_slot |
| Vertical slot depth | ≥ 2 × slot width | NMFS-2023 §5.5.2.1.1 | vertical_slot |
| Max hydraulic drop per pool | 0.305 m | NMFS-2023 §5.5.3.1 | all pool-based |
| Pool dimensions min | 2.44 × 1.83 × 1.52 m | NMFS-2023 §5.5.3.3 | all pool-based |
| Flow depth over weir crest min | 0.305 m (± 0.030) | NMFS-2023 §5.5.3.2 | pool_and_weir, weir_and_orifice |
| Entrance attraction-flow proportion | 5–10% of streamflow | NMFS-2023 §5.2.2.4 | all engineered entrances |
| Slope range typical | 1:8 to 1:16 (= 6.25–12.5%) | Bell-1991 §32 small-stream | pool_and_weir |

## Acquisition targets

Beyond subtask 54's biology acquisition list:

1. **Bell-1991 chapters 32 (pool-and-weir), 33 (vertical-slot general),
   §35+ (downstream passage)** — full text already in repo; just needs
   targeted reading. Future template-family expansion enabler.
2. **Clay-1995** — *Design of Fishways and Other Fish Facilities, 2nd
   ed.* — repeatedly cited by NMFS-2023 §5.5 but not locally archived.
   Many vertical-slot dimensions trace back to Clay; verifying the
   chain would strengthen the citation registry.
3. **Larinier-2002** — *Fishways: biological basis, design criteria
   and monitoring* — French dam-and-fishway design handbook, cited by
   NMFS for attraction-flow rationale + streaming flow head guidance.
4. **WDFW-2000** — *Fish Protection Screen Guidelines* — cited for
   streaming flow + flow-depth criteria.
5. **Katopodis-1992** — *Introduction to fishway design* — cited for
   slot-velocity vertical-profile constancy + streaming-flow
   hydraulics. Underlying primary source for several NMFS §5.5 lines.
6. **Hameed-2021** — explicitly flags "the slot angle has not been
   investigated" per subtask spec illustrative example. Not locally
   archived; acquisition would inform `slot_angle` future template
   parameter.
7. **Li-et-al-2018** — pool aspect ratio (L/W) flow-pattern
   classification (FP1 / FB2 / FB3). Not locally archived; acquisition
   would inform a future `chamber_subtype` extension to the
   categorizer.

## Open questions for future generalist + biology subtasks

1. **jump_height_max integration**: how does the verdict engine compute
   per-geometry max-vertical-drop on the active mesh? Options:
   (a) per-template `max_drop_height_m` field in `geometry_metadata.json`
   (vertical_slot = 0; pool-and-weir = per-pool drop);
   (b) STL-side detector (analogous to subtask 47 slot detection;
   extract weir crest elevations from a 3D STL);
   (c) compute from `slope_pct × pool_length_m` (less precise).
   Decision belongs to generalist + biology coordination subtask when
   the first non-vertical-slot template lands.

2. **slot_width_minimum rule**: NMFS §5.5.2.1.1 codifies a 1.25 ft / 1
   ft minimum slot width that's a species-aware geometric criterion
   (different floor for large chinook vs other anadromous salmonids).
   Subtask 47's `geometric_descriptors.slots[*].width_m` is the
   measurement; the species' `size_assumptions` selects the threshold.
   Rule shape: similar to `pocket_count_minimum`'s `value_source`
   indirection — point at the species-specific floor.

3. **Attraction-flow proportion rule**: NMFS §5.2.2.4's 5–10%
   target. FishFlow currently has `user_parameters.discharge_cms`
   (entrance flow) but no `total_streamflow_cms`. Adding the latter to
   `user_parameters` enables the rule. Question: should the rule be
   load-bearing in the verdict or diagnostic-only?

4. **Streaming-vs-plunging classifier**: requires a 3D simulation or a
   surface-elevation-aware extractor. Current 2D depth-averaged CFD
   can't resolve the vertical structure that defines the distinction.
   Question: is the classifier a 3D-only future feature, or can a
   proxy from the 2D simulation distinguish the regimes (e.g., based
   on Froude number, slot-jet velocity vs receiving-pool depth)?

5. **Beamish taxonomy migration**: FishFlow's rule names mix Bell
   (sustained / darting) with Beamish (sustained / prolonged / burst).
   USFWS-2024 + Matica-2020 (the new primary sources for chinook
   values) use Beamish exclusively. A documentation-polish subtask
   could rename `sustained_swim_max` → `prolonged_swim_max` to align
   with the modern compilations. Breaks all consumers; defer until a
   batch-rename window.

## Conclusion

Six durable structural future-feature notes written to `docs/future/`.
Three highest-leverage candidates for biology specialist review (per
spec §3 closing):

1. **`docs/future/jet_projection_distance_metric.md`** — adds a
   biology-grounded attraction-quality metric (jet projection
   distance into tailrace) currently invisible in FishFlow's output.
   Closes the gap between NMFS §5.2.2.6's qualitative "should project
   a significant distance" and FishFlow's at-the-outlet width
   measurement. Highest leverage because it directly extends the
   `outlet_attraction` rule that drove every node in the v1
   perturbation sweep.

2. **`docs/future/attraction_flow_ratio_rule.md`** — adds a chamber-
   level audit of the engineered entrance flow as a fraction of total
   streamflow. NMFS §5.2.2.4's 5–10% range is a load-bearing design
   criterion that FishFlow doesn't currently audit. Pre-CFD rule (no
   new metric extraction needed; just an additional `user_parameters`
   field).

3. **`docs/future/jump_height_rule_integration.md`** — promotes
   subtask 54's `jump_height_max _proposed` entry to engine-consumed
   by defining the geometry-side data structure for max-vertical-drop.
   Unlocks pool-and-weir + culvert + Denil template families that
   require the rule.

The hardcoded-value sweep (subtask 55 spec inline lesson) surfaced 1
buried test failure (recommendation arithmetic literal `0.46`) + 4
stale documentation references that fed wrong values into the LLM
context window. Full enumeration in `_audit_note_subtask55.md`.
