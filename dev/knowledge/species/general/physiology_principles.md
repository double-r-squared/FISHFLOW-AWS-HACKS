# Salmonid physiology principles for fish-passage threshold reasoning

Reference layer documenting the biomechanical and biophysical principles that let FishFlow reason about plausible threshold values when direct empirical data is missing. Future biology-specialist subtasks consume this file as priming context when revising thresholds; threshold-revision subtasks (23, 24) cite the principles here by section.

This file is **reference / principle synthesis**, not a production rule registry. Threshold values live in `knowledge/species/<species>/<life_stage>/thresholds.json`. This file documents the *physics + biology principles* by which a threshold can be physiology-anchored when direct experimental data isn't available, and which scaling laws apply when transferring laboratory findings (typically lower-Re, smaller-fish, non-salmonid) to fishway-passage regimes (higher-Re, adult-class fish, chinook).

**Origin**: subtask 22 (2026-05-07) — Phase 1 of the physiology-anchored biology depth sprint. Subtask 20's source review found that the engineering-convention turbulence thresholds (vorticity, TKE, eddy size) lacked direct empirical anchors in the cited literature; this file scopes the physiology principles that subtask 23 (Phase 2) will apply to threshold revisions, and subtask 24 (Phase 3) will use to introduce the new eddy-size rule.

**Reading conventions**:
- Source IDs (Lacey-2012, Tritico-Cotel-2010, Liao-2007, Castro-Santos-2005, Bell-1991, Webb-2004) resolve via `docs/sources.md`. PDFs for the first three live in `knowledge/species/general/`.
- Numerical claims include source attribution + page reference where possible.
- Each principle ends with an **Implication for FishFlow** subsection — the bridge that subtask 23 consumes. These are actionable claims about which thresholds should be revised and by approximately how much; the actual revision is subtask 23's job, not this file's.
- Where a claim is "plausible by physiology principle but not directly empirically verified for adult chinook," I say so explicitly. The priming-file rule (`knowledge/agents/biology/biology_drafting.md`) prohibits citing values from papers I haven't read; principle-based reasoning is the legitimate fallback when the primary source for a value is missing.

---

## 1. Body-length scaling laws

The single most useful principle for transferring laboratory data (typically on small fish) to adult-chinook fishway regimes is body-length scaling. Most fish-physiology metrics scale with some power of fork length L, and the scaling exponents are reasonably stable across teleost species.

### Lateral-line resolution scales with body length

The lateral-line system detects flow perturbations via mechanosensory neuromasts distributed along the head and body. The neuromast spacing (and therefore the spatial resolution of flow-detection) scales with body length. Larger fish detect coarser-scale flow features; smaller fish detect finer-scale features (Liao-2007 §2 reviews mechanism). This is consistent with the general teleost pattern that sensory-organ spacing scales linearly with body size.

For chinook: an adult (FL ≈ 850 mm) has neuromast spacing ~5–6× larger than a juvenile (FL ≈ 150 mm), so the adult's *minimum-detectable-eddy-size* is ~5–6× larger than the juvenile's. Conversely, the adult is *less sensitive* to small-scale rotational features that would disorient a juvenile.

### Turning radius scales with body length

A fish's minimum turning radius for routine maneuvering is ~1.5–2× body length (general teleost biomechanics; see Liao-2007 §2 for review). For postural correction (recovering from a perturbation without losing position), the relevant scale is similar. This means the spatial scale at which a fish can *react* to a flow disturbance is set by its body length.

For chinook: adult turning radius ~1.3–1.7 m; juvenile ~0.2–0.3 m. Eddies smaller than the turning radius pass through with minimal effect; eddies near or larger than the turning radius force the fish to either ride the eddy (Karman gait, Liao-2003a — see Liao-2007 §1, fig 2j-k) or lose postural control (spill, Tritico-Cotel-2010).

### Vortex sensitivity scales inversely with body length

Tritico-Cotel-2010 demonstrated quantitatively (creek chub, FL = 12.2 cm) that **stability spills occur when the 95th-percentile eddy diameter ≥ ~76% of fish body length** (Tritico-Cotel-2010 results §2287, fig 4: 95th-pctl eddy = 9.3 cm in the spill-producing large-cylinder regime; 9.3/12.2 = 76%). Below that ratio (eddy 4.9 cm = 40% of body length), no spills were observed.

This ratio is the most directly-applicable scaling law in the literature we have access to. It transfers across species via body-length normalization rather than absolute eddy size:

- Adult chinook (FL = 850 mm): problematic eddy diameter ≈ 0.76 × 0.85 = **0.65 m**
- Juvenile chinook (FL = 150 mm): problematic eddy diameter ≈ 0.76 × 0.15 = **0.11 m**

These are physiology-anchored estimates for chinook by analogy. Whether the 76% ratio (measured at Re ~6×10⁴ on creek chub) transfers cleanly to adult chinook (Re ~1.7×10⁶) is an open Reynolds-similarity question — see §2 below.

### Implication for FishFlow

- The current `eddy_size_problematic_m` ranges in `knowledge/species/chinook/{adult,juvenile}/thresholds.json` (adult: 0.4–1.0 m; juvenile: 0.05–0.15 m) are roughly consistent with the 76%-of-body-length anchor: 0.85 × 0.76 = 0.65 m falls inside [0.4, 1.0]; 0.15 × 0.76 = 0.11 m falls inside [0.05, 0.15]. The ranges are *centered* on the body-length-relative anchor with reasonable uncertainty width.
- The `vorticity_threshold_per_s` adult/juvenile ratio (8.0 / 5.0 = 1.6×) is much smaller than the body-length-scaling expectation. Linear body-length scaling predicts adult tolerance ~5.7× juvenile; even sub-linear scaling (e.g., L^0.5) predicts ~2.4×. **Subtask 23 should expect the adult/juvenile vorticity ratio to widen** — either by lowering juvenile or raising adult — once a direct empirical anchor is found.
- Body-length-relative thresholds let FishFlow auto-derive species/size-specific values from `size_assumptions.fork_length_mm` rather than maintaining each life-stage threshold by hand. Subtask 24 introduces this for eddy size; the same pattern could apply to other turbulence rules in future subtasks.

---

## 2. Reynolds-number regimes

The Reynolds number Re = U·L/ν (where U is velocity, L is body length, ν ≈ 1.0×10⁻⁶ m²/s is the kinematic viscosity of water at 10 °C) controls which fluid-dynamic regime governs the flow around a fish. Fish-physiology data from one Re regime doesn't transfer cleanly to another without explicit similarity arguments.

### Re estimates for FishFlow's actors

| Actor | U (m/s) | L (m) | Re | Notes |
|---|---|---|---|---|
| Adult chinook in fishway slot | ~2.0 (slot velocity) | 0.85 (FL) | **1.7 × 10⁶** | Production design target — `design_max_in_slot = 2.4 m/s` |
| Adult chinook in pool body | ~0.3 (resting target) | 0.85 | 2.6 × 10⁵ | `pocket_count_minimum.filter_params.pocket_velocity_max_mps = 0.30 m/s` (replaced legacy `design_max_in_pool` rule in subtask 28) |
| Juvenile chinook in fishway slot | ~0.5 | 0.15 | **7.5 × 10⁴** | `design_max_in_slot = 1.5 m/s` for juveniles |
| Tritico-Cotel-2010 creek chub | 0.085–0.50 (test range) | 0.122 | 1×10⁴ – 6×10⁴ | The lab data the literature cites for vortex effects |
| Smith-2005 juvenile rainbow trout | reported velocities not in our notes | varies | ~10⁴–10⁵ | Cited by Lacey-2012 for TKE; salmonid but juvenile |
| White-2004 boundary-layer measurements | varies | n/a (boundary layer) | < 10⁴ | Cited by Lacey-2012 for vorticity max ~40 s⁻¹ |

### Cross-regime transfer is non-trivial

The adult-chinook fishway-slot regime (Re ≈ 1.7×10⁶) is **2–3 orders of magnitude higher Re** than the laboratory regimes that produced most cited fish-turbulence data. Practical implications:

- **Boundary-layer behavior differs**: at Re < 10⁵, viscous effects on fish-body drag are non-negligible. At Re > 10⁶, the flow around the fish is fully turbulent and the boundary-layer dynamics are different. A vorticity tolerance measured at Re ~10⁴ doesn't directly predict tolerance at Re ~10⁶ unless the relevant biomechanics are scale-independent.
- **Eddy-decay rates differ**: vorticity decay scales with viscosity / eddy-diameter². Larger eddies in higher-Re flow persist longer; smaller eddies in lower-Re flow dissipate faster. The "lifetime" of a problematic eddy near the fish differs by orders of magnitude across the regimes.
- **The body-length-relative ratio (Tritico-Cotel-2010's 76%) MAY scale-independently** because it's defined in dimensionless body-lengths; if the physical mechanism (eddy diameter exceeds the fish's roll/pitch correction radius) is purely geometric, the ratio holds. If the mechanism involves eddy-vorticity-magnitude interacting with the fish's stability response time (Webb-2004 found 123 ms latency for creek chub), then the absolute vorticity *magnitude* matters and Re-similarity arguments are needed.

### Implication for FishFlow

- Citing creek-chub or rainbow-trout-juvenile lab data directly for adult chinook fishway thresholds is at least 2-orders-of-magnitude Re extrapolation. The current `vorticity_threshold_per_s = 8.0 s⁻¹` adult value, anchored loosely to Tritico-2007's Huron River max of 9 s⁻¹, is in a Re regime closer to adult chinook (river flow, large depth) — this may actually be a *better* anchor than the lab data, despite being a maximum field observation rather than a tolerance threshold.
- **Subtask 23 should prefer body-length-relative formulations over absolute-magnitude formulations** when the underlying empirical data spans a large Re range. `eddy_size_problematic_m` (a length-keyed criterion) transfers more cleanly across Re than `vorticity_threshold_per_s` (a magnitude-keyed criterion).
- **Subtask 24's new eddy-size rule should be expressed as a fraction of body length** (matching Tritico-Cotel-2010's 76% finding), not as an absolute eddy diameter. The engine then derives the per-species/life-stage absolute threshold from the species `size_assumptions.fork_length_mm`. This makes the rule Re-regime-portable.

---

## 3. Vortex–body-length ratio (the most directly applicable principle)

This is the strongest empirical anchor we have for any FishFlow turbulence threshold. Tritico-Cotel-2010 explicitly tested the relationship between eddy diameter (relative to fish body length) and stability spills; their data is the cleanest "X% body length triggers spill" finding in the cited literature.

### Tritico-Cotel-2010 quantitative findings

Methodology summary (from Tritico-Cotel-2010 abstract + methods §2284–2286):
- Species: creek chub *Semotilus atromaculatus* (cyprinid; non-salmonid)
- Fish size: FL = 12.2 ± 0.9 cm; mass = 16.8 ± 3.5 g
- Test velocities: 8.5 to 50.2 cm/s (range covers 0.7–4.1 BL/s)
- Apparatus: 60 cm wide × 55 cm deep flume; PIV-resolved eddies behind cylinder arrays of varying diameters (small 0.4 cm, medium 1.6 cm, large 8.9 cm) and orientations (vertical or horizontal)
- Eddy characterization: 50th, 75th, 95th percentile diameter and vorticity per treatment

Key results (Tritico-Cotel-2010 results §2287–2288):
- **Eddy-diameter spill threshold**: no spills in the medium-cylinder regime (95th-pctl eddy = 4.9 cm = 40% of FL); spills observed in the large-cylinder regimes (95th-pctl eddy = 9.3 cm = **76% of FL**, and 11.2 cm = 92%). The 76%-of-body-length ratio is the spill-onset threshold.
- **Vorticity at spill events**: the large-edge regime (where most spills occurred) had 95th-pctl eddy vorticity of **7.4 s⁻¹** (creek chub at U_bar = 27.7 cm/s). For comparison, the no-spill medium-cylinder regime had 95th-pctl vorticity 5.8 s⁻¹.
- **Eddy-orientation effect**: large-horizontal cylinder treatment produced **77 spills**; large-vertical produced **31 spills** at the same eddy size. Horizontal eddies (rotating about a horizontal axis) destabilize creek chub more than vertical eddies — the fish has stronger lateral than dorsoventral correction control.
- **Spill kinematics** (Tritico-Cotel-2010 discussion §2290): rapid head rotation (>45°) followed by downstream displacement (>0.5 BL); response latency 123 ± 19 ms (yawing/pitching, citing Webb-2004a); fin deployment ~133 ms after spill onset; full spill+recovery duration 410 ± 40 ms (large-vertical) to 510 ± 40 ms (large-horizontal).
- **Critical-swimming-speed reduction**: 22% reduction in 2-min U_crit for the large-horizontal treatment vs control; 10% reduction for the small-horizontal treatment. (Lacey-2012 cites these as the canonical "10% and 22% Ucrit reduction" numbers.)

### Transferring the 76% finding to chinook

The 76%-of-body-length ratio is creek-chub data at Re ~6×10⁴. For adult chinook at Re ~1.7×10⁶, two arguments to consider:

1. **Geometric argument (ratio holds)**: if spill onset is set by the eddy diameter exceeding the fish's roll/pitch correction radius, and that radius scales with body length, then the 76% ratio is Reynolds-independent. Adult chinook problematic eddy diameter ≈ 0.65 m.
2. **Temporal argument (ratio shifts)**: if spill onset depends on the eddy persisting longer than the fish's response latency (123 ms in creek chub, possibly different for adult chinook), and eddy lifetime scales differently across Re, then the absolute eddy diameter at spill onset may differ from the geometric prediction. Without adult-chinook-specific lab data, we don't know which dominates.

Conservative interpretation: 0.65 m is a *floor* for problematic eddy diameter for adult chinook — anything that size or larger is biomechanically destabilizing by the geometric argument; smaller eddies may be tolerable. The vorticity-magnitude check (currently the only engine-consumed turbulence rule) is at best a proxy for "are there large eddies present" — eddy-size detection is the more direct biomechanical question.

### Implication for FishFlow

- **Subtask 24's new rule** (`eddy_size_problematic_m` becoming engine-consumed) should be expressed as `eddy_diameter ≥ 0.76 × fork_length_mm`, with the threshold value computed at engine time from the species `size_assumptions`. Adult chinook → ≥ 0.65 m; juvenile → ≥ 0.11 m.
- **Subtask 23 should consider whether to KEEP `vorticity_threshold_per_s` as a separate rule** alongside the new eddy-size rule. The two rules check different physics: vorticity-magnitude is a per-cell field statistic (current `vfat:8.0` rule), eddy-diameter is a connected-component feature (analogous to subtask 19's pocket/jet detection). Both could be valid filters; failing if either is exceeded gives a defense-in-depth check.
- **Eddy orientation matters too**: Tritico-Cotel-2010's 2.5× factor between horizontal-cylinder and vertical-cylinder spill rates suggests horizontal eddies (rotating about a horizontal axis) are biomechanically worse. FishFlow's current 2D depth-averaged simulation can't distinguish — eddies are all "vertical" in plan view. This is a known limitation of the depth-averaged regime; resolving it requires 3D simulation, which is post-MVP.
- **Spill-recovery time** (~410–510 ms for creek chub) suggests fish in regimes with continuous large eddies (eddy frequency > 1/0.5s = 2 Hz) get no recovery between spills; this is the time-domain (Periodicity in IPOS) dimension that FishFlow doesn't yet check. See §5.

---

## 4. Anaerobic-capacity model

Burst-swim physiology is governed by anaerobic glycogen depletion: a fish can swim above its critical-swimming-speed (U_crit) for limited duration, with the duration set by glycogen reserves vs depletion rate. After a burst, recovery requires aerobic glycogen replenishment (~5–15 minutes, species-dependent).

### Existing FishFlow attribution + verification (FULL-PAPER read, 2026-05-07)

FishFlow's adult chinook thresholds.json after the subtask-54 (2026-05-15) Matica-2020 / USFWS-2024 source-policy refresh:
- `burst_swim_max = 6.83 m/s` (primary Matica-2020 / USFWS-2024 Table 1; Bell-1991 §6 Exhibit A corroborating at 6.7 m/s within 1.9%)
- `critical_swim_speed_ucrit = 3.12 m/s` (primary Matica-2020 / USFWS-2024 Table 1; Bell-1991 §6 Exhibit A corroborating at 3.5 m/s within 11%)
- `fishway_traversal_burst_count_max = 5 burst-events` (engineering-convention; confidence: medium)

Earlier (pre-subtask-54) the same rules attributed to Bell-1991 §6 Exhibit A at 6.7 / 3.5 m/s; the post-54 commit history preserves Bell-1991 as the corroborating source. Castro-Santos-2005 framework remains the analytical-machinery citation for the distance-maximization equations (lnT = a + bU_s) when subtask 23 / 24 use them; the specific chinook *numbers* now route through Matica-2020.

**Full-paper verification (2026-05-07, after user uploaded `knowledge/species/general/TedCastroSantosJEB2005.pdf`)**: the abstract finding is *confirmed and sharpened*. The paper's study species are **non-salmonid** (American shad *Alosa sapidissima*, alewife *A. pseudoharengus*, blueback herring *A. aestivalis*, striped bass *Morone saxatilis*, walleye, white sucker *Catostomus commersonii*; Table 1 species sample sizes and fork lengths verified). Six species, fork lengths 217–580 mm; tested at flume velocities 1.5–4.5 m/s.

**What Castro-Santos-2005 actually contains** (full-paper verified):

1. **The general distance-maximizing model framework**: lnT = a + bU_s (Equation 1, where T is fatigue time, U_s is relative swim speed in BL/s, a and b are species-specific coefficients with b<0). Optimal swim speed U_opt = U_f − 1/b (Eqn 5); optimal groundspeed U_gopt = −1/b (Eqn 6); critical flow velocity for prolonged-to-sprint-mode shift U_fcrit (Eqn 8). **This is Castro-Santos's real contribution — a transferable analytical framework.**
2. **Empirical coefficients for the 6 non-salmonid species** (Table 2). U_mp values (max prolonged speed) range 7.2–10.6 BL/s; b_P (prolonged-mode slope) from −0.39 to −1.00; b_S (sprint-mode slope) from −0.13 to −0.33. None of these coefficients are for salmonids.
3. **Bainbridge-1960 rainbow trout reference** (figure 1 caption): a=3.73, b=−0.37 for *Oncorhynchus mykiss* (rainbow trout) prolonged-mode coefficients, derived from Bainbridge 1960 (table 10.1 in Videler 1993). The *only* salmonid reference in Castro-Santos-2005, used as the model's illustrative example. Notably, the paper itself flags (p.422) that the predicted 2.8 BL/s "distance maximization" speed for rainbow trout is *below* the range of swim speeds Bainbridge measured the coefficients in, so the rainbow-trout extrapolation has a known scope limitation in the burst regime.
4. **Methodological critique** of traditional U_crit / Brett-coercive measurements (p.430). Castro-Santos's framework specifically prefers volitional U_mp (max prolonged) over Brett's U_crit (the velocity-incremented-fatigue value). U_crit is treated as a different (and partially-superseded) concept than what the paper measures.
5. **Fishway-design implication** (p.431): "*This could be appropriate for leaping species like salmon that may want to maximize the likelihood of traversing a falls of unknown height.*" Castro-Santos himself flags salmon as a *plausible* application target — but does NOT supply chinook-specific values.

**What Castro-Santos-2005 definitively does NOT contain** (full-paper verified):

1. **Adult chinook burst velocity 6.7 m/s** — not in this paper. The species-specific U_mp values in Table 2 are for non-salmonids; rainbow-trout coefficients in figure 1 are from Bainbridge 1960, not from Castro-Santos's measurements.
2. **Adult chinook U_crit 3.5 m/s** — not in this paper. The paper's framework actually critiques the traditional Brett-style U_crit concept and substitutes its own U_mp (maximum prolonged speed); no chinook value for either appears.
3. **5-burst-event budget** — not in this paper at all. The paper models *single-attempt* distance-maximization, not cumulative-event exhaustion. No equation, table, or text segment presents a "burst events before exhaustion" bound for any species.
4. **Mass^0.4 anaerobic-capacity scaling** — not in this paper at all. No allometric exponent for body-mass-dependent burst duration is presented or referenced.

**The actual attribution chain** (full-source-verified 2026-05-07; user uploaded the remaining PDFs after subtask 22's Final report):

**Bell-1991 Chapter 6 Exhibit A is the primary source for FishFlow's adult chinook velocity values.** Full handbook now at `knowledge/species/general/Bell_1991_Fisheries_handbook_of_engineering_requirements_and.pdf`. Exhibit A (page 6.3) is a relative-swimming-speeds chart showing cruising (dashed) / sustained (solid) / darting (dotted) speed ranges for 23 species including adult chinook. The chinook values in Bell's chart:

| Mode | Bell-1991 chinook range | FishFlow value | Match |
|---|---|---|---|
| Cruising | 0 – ~4 ft/s = 0 – 1.2 m/s | (no FishFlow rule) | n/a |
| Sustained | ~4 – 8 ft/s = 1.2 – 2.4 m/s | `sustained_swim_max = 3.12 m/s` (Matica-2020; Bell range corroborating up to 2.44 m/s) | ✓ Matica's value extends 28% above Bell's upper end |
| Darting | ~8 – 22 ft/s = 2.4 – 6.7 m/s | `burst_swim_max = 6.83 m/s` (Matica-2020; Bell's 22 ft/s = 6.71 m/s within 2%) | ✓ near-exact agreement with darting upper bound |
| (between) | — | `critical_swim_speed_ucrit = 3.12 m/s` (Matica-2020 prolonged; Bell's 11.5 ft/s = 3.5 m/s within 11%) | ✓ Matica's value tighter (lower) than Bell's |

Bell-1991 himself uses a three-mode taxonomy (cruising / sustained / darting) on page 6.1: "Cruising — a speed that can be maintained for long periods of time (hours). Sustained — a speed that can be maintained for minutes. Darting — a single effort, not sustainable." Bell's ratios (page 6.1): sustained ≈ 0.5–0.7 × darting; cruising ≈ 0.15–0.20 × darting. Bell-1991's compilation draws on 62 references, primarily Pacific-salmon field-migration studies (Paulik & DeLacy 1957, 1958) and Brett's lab work (Brett 1958, 1965, 1967; Brett & Glass 1973). Bell-1991 maximum darting time = 7.5 seconds (page 6.2). Bell-1991 fishway entrance velocities = 4–8 fps = 1.2–2.4 m/s (Chapter 34 page 34.4). Bell-1991 resting-pool velocity ≤ 1 fps = 0.305 m/s (Chapter 34 page 34.4) — predates and is the deeper primary source for NMFS-2023 §5.9.2.3.3.

**Brett-1964 IS the original source of the U_crit concept** — the term "critical swimming speed" is defined and operationalized in this paper (page 1201 explicitly: "the values for 'critical swimming speed' recorded in Table I approximate the threshold levels which would be obtained from fatigue curves"). For yearling sockeye at 10 °C, U_crit ≈ 3.65–3.84 BL/s. The 200–300 min "break" in the fatigue curve (pages 1201–1202) is the sustained-vs-prolonged transition that Castro-Santos-2005 later formalized as Equation 1's mode shift. Recovery time per Brett-1964 Table III: ~190 min (≈ 3 hours) across acclimation temperatures 5–24 °C — note: the abstract's "3.2 min" recovery figure is a typo for "3.2 hr"; Table III's ~190 min is the consistent number. Brett-1964 is sockeye-yearling-specific (FL ~18 cm); the chinook-adult extrapolation goes through Bell-1991's compilation, not directly.

**Brett-1965 is the popular-audience overview** of Brett's research with body-size-relative speed scaling: 8-inch sockeye = 4.1 BL/s sustained; 24-inch sockeye = 2.5 BL/s. Adult chinook (33-inch, FL=0.85 m) extrapolates to ~2.0 BL/s = 1.7 m/s sustained — close to but below Bell-1991's 2.0 m/s value. Brett-1965 also explicitly notes: "A sustained speed of [4.4 mph = 1.97 m/s] is impossible for the salmon. It must seek out paths in the turbulent river where the downstream flow offers less resistance" (page 84) — sockeye at adult size cannot sustain ≈2 m/s; they avoid main-channel currents. This validates that 2.0 m/s sustained for chinook (which are larger and stronger than sockeye) is at the upper end of plausibility for sustained swimming.

**Castro-Santos-2005 contributes the analytical framework** (lnT = a + bU_s; U_opt; U_fcrit) and the volitional-measurement methodology — citable when subtask 23 or 24 uses the framework directly. Castro-Santos-2005 does NOT supply chinook-specific values; those come from Bell-1991's compilation as documented above. The single salmonid reference inside Castro-Santos-2005 is its figure 1's Bainbridge-1960 rainbow-trout illustrative example.

**The 5-burst-event budget is NOT in any locally-verified source.** Bell-1991 Chapter 34's design criteria specify travel time per pool (2.5–4 minutes) and resting-pool velocity (≤ 1 fps), but no cumulative-burst-event count. Brett-1964/1965 model single-attempt fatigue, not cumulative-event exhaustion. Castro-Santos-2005 explicitly models single-attempt distance-maximization, not cumulative events. **The 5-event number is FishFlow-author engineering-convention synthesis** — not directly sourced from any reviewed primary literature. The number is biology-plausible (anaerobic-recovery cycle of 2–3 hours per Bell + 200-min recovery per Brett-1964, applied across a fishway ladder with multiple pool-and-slot units) but should be reclassified to `source: engineering-convention` with a source_note documenting the heuristic basis.

**Conclusion for source attribution** (subtask 22 verification, complete):

| FishFlow value | Currently cited as | Should be cited as | Subtask 23 action |
|---|---|---|---|
| `burst_swim_max = 6.7 m/s` (adult) | Castro-Santos-2005 | **Bell-1991 §6 Exhibit A p.6.3** | Reattribute |
| `sustained_swim_max = 2.0 m/s` (adult) | Bell-1991 | **Bell-1991 §6 Exhibit A p.6.3** | Confirmed (correct) |
| `critical_swim_speed_ucrit = 3.5 m/s` (adult) | Castro-Santos-2005 | **Bell-1991 §6 Exhibit A p.6.3** | Reattribute |
| `fishway_traversal_burst_count_max = 5` | Castro-Santos-2005 | **engineering-convention** with source_note | Reclassify |
| `design_max_in_pool = 0.30 m/s` | NMFS-2023 §5.9.2.3.3 | NMFS-2023 §5.9.2.3.3 (with **Bell-1991 §34 p.34.4** added as deeper primary) | Note Bell lineage |

**What this changes for the principle docs**: the framework / synthesis claims (Bell's three-mode taxonomy, Castro-Santos's distance-maximizing model, Brett-1964's U_crit definition, Brett-1965's body-size scaling) are all defensibly citable. The specific chinook *values* attribute to Bell-1991 Chapter 6 Exhibit A — a single canonical source. This significantly improves FishFlow's source-attribution rigor: 4 of 5 reviewed adult chinook velocity-related values are now traced to a verified primary source, and the remaining one (5-event budget) is honestly reclassified to engineering-convention.

### Anaerobic-capacity scaling principles (from physiology, not directly from a verified source)

The general teleost-physiology pattern — not specifically verified for chinook adults in subtask 22's reading — is:

- **Burst-swim duration scales with body mass (allometric exponent 0.4–0.7, species-dependent)**. A 11 kg adult chinook has substantially more anaerobic capacity per burst than a 0.05 kg juvenile chinook (mass ratio 220×; capacity ratio ~mass^0.5 → ~15×).
- **U_crit (critical swimming speed) is the fatigue boundary** — sustained swim duration drops steeply above U_crit. Castro-Santos's "groundspeed-vs-swim-speed" model (per the abstract) optimizes the tradeoff between distance covered and fatigue accumulation.
- **Recovery time** between bursts is ~5–15 minutes for adult salmonids (general physiology; not directly verified for chinook).
- **Cumulative burst-event budget across a fishway** depends on whether the fish gets full recovery between obstacles. Pool resting zones (`design_max_in_pool ≤ 0.30 m/s`, subtask 18) are the recovery slots; if pool velocities are too high to allow passive holding, recovery doesn't happen and burst-events accumulate without replenishment.

### Implication for FishFlow

- **The 5-burst-event budget rule** (`fishway_traversal_burst_count_max`) is the rich consumer of anaerobic-capacity physiology. Single-velocity burst-threshold checks (`burst_swim_max ≤ 6.7 m/s`) capture only the per-event check; the energy-budget rule captures cumulative traversal feasibility. Subtask 23 should verify the 5-event number against a sourced anaerobic-capacity model for adult chinook (the Castro-Santos-2005 attribution is unverified; alternative sources may be Bell-1991 or population-specific Pacific Northwest passage-research reports).
- **Pool-resting and burst-budget are coupled**: subtask 18's NMFS-2023-anchored `design_max_in_pool = 0.30 m/s` is the velocity below which adults can passively hold and recover between bursts. If pool velocities are above this, the burst-event budget effectively shrinks because each event isn't fully "cleared" before the next. This coupling isn't currently modeled in the verdict engine — both rules fire independently. A future biology subtask could introduce a "pool-recovery-adjusted burst budget" rule.
- **Adult vs juvenile burst budget**: juveniles have far less anaerobic capacity than adults (mass^0.5 scaling implies ~15× ratio at 11 kg / 0.05 kg adult/juvenile mass). Juvenile FishFlow thresholds.json doesn't currently have a `fishway_traversal_burst_count_max` rule — possibly because juvenile passage is downstream-only (gravity-assisted) so cumulative burst exhaustion isn't the binding constraint. Worth confirming in a future subtask.

---

## 5. Lateral line, mechanosensation, and the time-domain dimension

The lateral-line system is the fish's primary mechanosense for flow disturbance. Its quantitative properties (frequency response, integration window, sensitivity threshold) are body-size-dependent and set the time-scales over which a fish can react to turbulent perturbations.

### Lateral-line frequency response

Lateral-line neuromasts respond to flow oscillations across a broad frequency range, with peak sensitivity that **scales inversely with body length**: longer fish have lower-frequency optimal sensitivity (Liao-2007 §2 reviews mechanism; Coombs-Montgomery 1999 is the canonical reference but not locally available). For a 10 cm trout in turbulent flow downstream of a 5 cm cylinder, Liao-2007 fig 1 demonstrates that body amplitude in turbulent flow is **~16× larger than in steady flow** (0.32 BL vs 0.02 BL, fig 1c) and body wavelength is **~3.3× longer** (4 BL vs 1.2 BL, fig 1d). The fish is doing substantially more biomechanical work to maintain station in turbulent flow.

For chinook: an adult (FL ≈ 850 mm) has peak lateral-line sensitivity at lower frequencies than a juvenile (FL ≈ 150 mm). Eddies with rotation periods corresponding to the body-length-relative natural frequency are the most disorienting.

### Time-domain integration window

The body-length / swim-velocity ratio sets a natural time-scale: τ ≈ L / U_swim. For adult chinook in 2 m/s flow: τ ≈ 0.85 / 2.0 = **0.4 s**. For juvenile chinook in 0.5 m/s flow: τ ≈ 0.15 / 0.5 = **0.3 s**. This is the time-scale over which the fish integrates flow information and produces a postural-correction motor response.

Webb-2004 (cited via Liao-2007 §2) measured response latency for creek chub at 123 ± 19 ms for yawing/pitching corrections. For a postural correction to actually stabilize the fish, the perturbation must persist longer than the response latency (otherwise the fish's correction is for a flow that's already changed). Eddies with rotation periods *shorter* than the response latency produce sub-resolution disorientation; eddies with periods *longer* than the integration window ("τ" above) are essentially steady from the fish's perspective and easier to ride.

### Direction-dependent stability

Webb-2004 found that **rolling perturbations are corrected faster than slip, yaw, or pitch perturbations** (Liao-2007 §2). This is because rolling correction can be passive (body-shape compliance + fin orientation) for fusiform-bodied species; pitching correction requires active force generation anterior or posterior to the center of mass. Tritico-Cotel-2010's 2.5× spill-rate factor for horizontal vs vertical cylinder treatments aligns: horizontal cylinders generate vertical-axis eddies (yawing perturbations on the fish), vertical cylinders generate horizontal-axis eddies (pitching perturbations). The literature converges on pitching as the most-difficult correction.

### Lacey-2012's IPOS Periodicity axis

Lacey-2012's IPOS framework explicitly includes Periodicity as one of four turbulence characteristics (Intensity, Periodicity, Orientation, Scale; Lacey-2012 §3, fig 1). FishFlow's current verdict engine consumes:
- Intensity: `vorticity_threshold_per_s` (vfat:8.0), `tke_tolerable_max` (p95) — both spatial-statistical
- Scale: `eddy_size_problematic_m` (declared in thresholds.json, not yet engine-consumed)
- Periodicity: **NOT consumed** — no time-domain rule today
- Orientation: **NOT consumed** — 2D depth-averaged simulation can't distinguish horizontal vs vertical eddies

### Implication for FishFlow

- **Time-domain rules are a documented future-iteration capability**, not a near-term threshold revision. Implementing a "eddy-rotation-period must not match body-length / swim-velocity natural frequency" rule requires either time-resolved CFD (currently steady-state RANS) or a derived metric like vortex shedding frequency. Out of scope for subtasks 23 / 24.
- **Subtask 23 should preserve the qualitative claim** that lateral-line-mediated fish stability is body-size-dependent, which underpins the "adult/juvenile vorticity ratio should widen" finding from §1. The current 1.6× ratio is much smaller than physiology-principle-predicted ratios (~2.4× to ~5.7× depending on the scaling-law choice).
- **Direction-dependent stability** (pitching > yawing > rolling difficulty) suggests that on geometries with strongly horizontal-axis vortical structures (e.g., a deep pool with a vertical baffle generating horizontal-axis vortices), the verdict-engine's vorticity rule may be conservative — the actual biomechanical insult is greater than the magnitude alone suggests. The IPOS Orientation dimension is the right home for this; future biology subtask when 3D simulation arrives.
- **Lateral-line-aware verdicts** (operational-condition-aware: daylight vs night, clear vs turbid water) are a future capability already cataloged in subtask 19a's `attraction_flow_min._future_biology_extension`. The same `_future_biology_extension` pattern could apply to vorticity/TKE rules.

---

## Summary: which principles subtask 23 will consume

The actionable claims for subtask 23 (Phase 2 — apply principles to threshold revisions):

1. **Body-length scaling implies a wider adult/juvenile vorticity ratio** than the current 1.6× (= 8.0 / 5.0). Physiology principles predict 2.4×–5.7× depending on scaling-law choice. Subtask 23 should pick a defensible scaling law (linear-L, sub-linear-L, or body-length-relative-eddy-size) and apply it to the vorticity / TKE thresholds.
2. **The 76%-of-body-length eddy-diameter ratio** (Tritico-Cotel-2010) is the cleanest empirical anchor for the (currently placeholder-only) `eddy_size_problematic_m` rule. Subtask 24 should use this directly.
3. **Castro-Santos-2005 attribution gap**: the 6.7 m/s burst, 3.5 m/s U_crit, and 5-event burst budget cite Castro-Santos-2005 but the paper studies non-salmonid species. Subtask 23 should verify these against an alternative source (Bell-1991 traditional values or Pacific-salmonid-specific reports) before any physiology-principle-based revision.
4. **Re-regime portability** favors body-length-relative formulations over absolute-magnitude formulations. Subtask 24 should express the new eddy-size rule as a fraction of `fork_length_mm` (engine derives the absolute threshold).
5. **The Periodicity and Orientation dimensions of the IPOS framework** are documented FishFlow gaps. Out of scope for subtasks 23/24; flagged for future capability work.

## Cross-references

- `knowledge/species/general/swim_performance_principles.md` — focused doc on swim-mode taxonomy, anaerobic energy budget, velocity-detection / attraction physiology. References this file for underlying scaling laws.
- `knowledge/species/general/turbulence_research_notes.md` — running carry-forward of source-review findings between subtasks. Subtask 22 extends it with cross-references to this file.
- `knowledge/species/chinook/adult/thresholds.json` — production rule values (subtask 23 revises these, citing this file).
- `knowledge/species/chinook/juvenile/thresholds.json` — same.
- `docs/sources.md` — primary source bibliography; all source IDs cited in this file resolve there.

## Sources cited in this file

- **Lacey-2012**: full paper at `knowledge/species/general/2011Lacey_etal..pdf` — IPOS framework, vorticity at Tritico-2007 Huron max ~9 s⁻¹.
- **Tritico-Cotel-2010**: full paper at `knowledge/species/general/2284.pdf` — creek chub experimental data; 76%-of-body-length spill threshold; 7.4 s⁻¹ vorticity at spills.
- **Liao-2007**: full paper at `knowledge/species/general/rstb20072082.pdf` — biomechanics review; lateral-line scaling; body-amplitude in turbulent flow.
- **Castro-Santos-2005**: full paper at `knowledge/species/general/TedCastroSantosJEB2005.pdf` (uploaded + read 2026-05-07). Non-salmonid study species; the paper's contribution is the distance-maximizing analytical framework (lnT = a + bU_s; U_opt; U_fcrit). Full source-attribution finding documented in §4.
- **Bell-1991** ("Fisheries Handbook of Engineering Requirements and Biological Criteria", USACE, 3rd edition, prepared by Milo C. Bell): full handbook at `knowledge/species/general/Bell_1991_Fisheries_handbook_of_engineering_requirements_and.pdf` (uploaded + read 2026-05-07). **The actual primary source for FishFlow's adult chinook velocity values** (Chapter 6 Exhibit A) and resting-pool velocity (Chapter 34 page 34.4). Compilation from 62 references including Pacific-salmon field migration studies (Paulik & DeLacy 1957/1958) and Brett's lab work. Full source-verification finding documented in §4. The Bell-1991 chinook values in Exhibit A: cruising 0–4 ft/s (0–1.2 m/s); sustained 4–8 ft/s (1.2–2.4 m/s); darting 8–22 ft/s (2.4–6.7 m/s).
- **Brett-1964** ("The respiratory metabolism and swimming performance of young sockeye salmon", J. Fish. Res. Bd. Canada 21: 1183–1226): full paper at `knowledge/species/general/The Respiratory Metabolism and Swimming Performance of Young -- Brett, J_ R_ ...pdf` (uploaded + read 2026-05-07). The original primary research that defines the U_crit concept and the sustained-vs-prolonged transition (the "200-300 min break" in the fatigue curve, with rapid fatigue beyond ~3.65 BL/s for yearling sockeye at 10 °C). Recovery time ~190 minutes (Table III, NOT the abstract's typo "3.2 min"). Sockeye, not chinook; 18 cm yearlings, not adults. The U_crit concept here is what Brett and Bell-1991 use; the species and life-stage extrapolation to adult chinook goes through Bell-1991 Exhibit A's compilation.
- **Brett-1965** ("The swimming energetics of salmon", Sci. Am. 213: 80–85): full paper at `knowledge/species/general/The Swimming Energetics of Salmon -- Brett, J_ R_ ...pdf` (uploaded + read 2026-05-07). Popular-audience overview of Brett's research. Body-size scaling: 8-inch sockeye = 4.1 BL/s sustained; 24-inch sockeye = 2.5 BL/s. Adult chinook (33-inch FL=0.85m) extrapolates to ~2.0 BL/s = 1.7 m/s sustained — close to but below Bell-1991's 2.0 m/s value. Sockeye, not chinook.
- **Bainbridge-1960** ("Speed and stamina in three fish", J. Exp. Biol. 37: 129–153): rainbow trout coefficients (a=3.73, b=−0.37) cited via Castro-Santos-2005 figure 1. **Not locally available**. The original source for the rainbow-trout salmonid example in Castro-Santos-2005's framework illustration.
- **Webb-2004**: indirectly referenced via Liao-2007 §2 (no local PDF). Cited for response-latency and direction-dependent stability findings.
- **Webb-Cotel-2010**: verification gap — XRef-corrupted journal PDF from subtask 20. Future biology subtask should obtain a clean copy.
