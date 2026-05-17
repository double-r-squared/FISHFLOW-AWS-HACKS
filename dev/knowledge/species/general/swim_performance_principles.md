# Swim-performance principles for fish-passage threshold reasoning

Focused reference layer on the swim-physiology side of the biology layer. Companion to `physiology_principles.md` (the broader biomechanics/biophysics file) — this file zooms in on swim-mode taxonomy, anaerobic energy budget, and velocity-detection physiology. Future biology-specialist subtasks consume this file when refining the swim-velocity / energy-budget thresholds.

**Reading conventions** are inherited from `physiology_principles.md`: source IDs resolve via `docs/sources.md`; numerical claims include source attribution; "Implication for FishFlow" subsections bridge to threshold revisions; explicit acknowledgment when a claim is principle-based rather than directly verified.

**Origin**: subtask 22 (2026-05-07).

---

## 1. Swim-mode taxonomy: cruise / sustained / prolonged / burst

Salmonid swim biomechanics is conventionally partitioned into four modes by time-scale and energetic basis. The transitions between modes are the natural anchors for FishFlow's velocity thresholds.

| Mode | Time scale | Energetic basis | Typical adult chinook velocity (FL ≈ 850 mm) | Typical juvenile chinook velocity (FL ≈ 150 mm) |
|---|---|---|---|---|
| **Cruise** | hours+ | aerobic, low metabolic cost | ≤ ~0.6 m/s (≤ ~0.7 BL/s) | ≤ ~0.1 m/s |
| **Sustained (Beamish prolonged 20 s – 200 min; FishFlow `sustained_swim_max`)** | 30 s – minutes | aerobic | ~0.6 – 3.12 m/s (~0.7 – 3.7 BL/s) | ~0.1 – 0.76 m/s |
| **Prolonged sub-category: critical (Ucrit fatigue)** | ~10 minutes | mixed aerobic + anaerobic | ~3.12 m/s | ~0.30 m/s |
| **Burst** | seconds (< 20 s typically; 5–8 s at near-max) | anaerobic glycogen depletion | ~3.12 – 6.83 m/s (peak) | ~0.76 – 1.52 m/s |

Velocity values reflect the post-subtask-54 (2026-05-15) chinook thresholds.json after the Matica-2020 / USFWS-2024 source policy update: adult `sustained_swim_max = 3.12 m/s`, `critical_swim_speed_ucrit = 3.12 m/s`, `burst_swim_max = 6.83 m/s`; juvenile `sustained_swim_max = 0.76 m/s`, `critical_swim_speed_ucrit = 0.30 m/s`, `burst_swim_max = 1.52 m/s`. Bell-1991 §6 Exhibit A ranges below remain the corroborating older compilation; the table above tracks the active threshold values.

### Source-attribution status (per subtask 22 review, FULLY VERIFIED 2026-05-07)

After the user uploaded Bell-1991, Brett-1964, Brett-1965, and Castro-Santos-2005 to `knowledge/species/general/`, subtask 22 read all four directly and verified the source chain. **The actual primary source for FishFlow's adult chinook velocity values is Bell-1991 Chapter 6 Exhibit A, NOT Castro-Santos-2005.**

- **Bell-1991** ("Fisheries Handbook of Engineering Requirements and Biological Criteria", USACE 3rd edition prepared by Milo C. Bell): full handbook now at `knowledge/species/general/Bell_1991_Fisheries_handbook_of_engineering_requirements_and.pdf`. **Chapter 6 Exhibit A page 6.3** is the canonical relative-swimming-speeds chart — adult chinook ranges: cruising 0–4 ft/s (0–1.2 m/s); sustained 4–8 ft/s (1.2–2.4 m/s); darting 8–22 ft/s (2.4–6.7 m/s). FishFlow's values match Bell's chart: `burst_swim_max = 6.7 m/s` = top of darting; `sustained_swim_max = 2.0 m/s` (= 6.6 ft/s) = within sustained; `critical_swim_speed_ucrit = 3.5 m/s` (= 11.5 ft/s) = lower-darting / U_crit conventional. Bell himself uses the three-mode taxonomy (cruising / sustained / darting) on page 6.1. Bell maximum darting time = 7.5 sec (page 6.2); ratios sustained ≈ 0.5–0.7 × darting and cruising ≈ 0.15–0.20 × darting (page 6.1). Bell Chapter 34 page 34.4 entrance velocities = 4–8 fps (= 1.2–2.4 m/s); resting-pool velocity ≤ 1 fps (= 0.305 m/s — the deeper primary source for NMFS-2023 §5.9.2.3.3). Bell's compilation draws on 62 references including Pacific-salmon field migration studies (Paulik & DeLacy 1957, 1958) and Brett's lab work; the chinook values are an engineering-handbook compilation, not a single primary measurement.

- **Brett-1964** ("The respiratory metabolism and swimming performance of young sockeye salmon", J. Fish. Res. Bd. Canada 21: 1183–1226): full paper now at `knowledge/species/general/`. **Original source of the U_crit concept** (page 1201: "the values for 'critical swimming speed' recorded in Table I approximate the threshold levels which would be obtained from fatigue curves"). Yearling sockeye U_crit ≈ 3.65–3.84 BL/s at 10 °C. Recovery time ~190 min (Table III; the abstract's "3.2 min" is a typo for "3.2 hr" — Table III shows ~190 min consistently across temperatures 5–24 °C). Sockeye, 18-cm yearlings; chinook-adult extrapolation goes through Bell-1991's compilation.

- **Brett-1965** ("The swimming energetics of salmon", Sci. Am. 213: 80–85): full paper now at `knowledge/species/general/`. **Body-size scaling**: 8-inch sockeye = 4.1 BL/s sustained; 24-inch sockeye = 2.5 BL/s. Adult chinook (33-inch FL=0.85 m) extrapolates to ~2.0 BL/s = 1.7 m/s — close to but below Bell-1991's 2.0 m/s value. Brett-1965 explicitly states sockeye cannot sustain ≈2 m/s in main-channel current; chinook (larger, stronger) at 2.0 m/s is at the upper end of plausibility.

- **Castro-Santos-2005** for U_crit and burst-duration scaling. The paper's *real contribution* is the distance-maximizing analytical framework (lnT = a + bU_s; U_opt; U_fcrit). The paper does NOT supply the chinook-applicable 6.7 m/s burst, 3.5 m/s U_crit, or 5-event burst budget — those come from Bell-1991 Exhibit A (verified 2026-05-07). The Castro-Santos-2005 *framework* citation IS legitimately usable when subtask 23 or 24 applies the U_opt / U_fcrit machinery directly; the *specific chinook values* attribution belongs to Bell-1991.

- **`fishway_traversal_burst_count_max = 5` is NOT in Bell-1991** (verified by full-text grep of Chapters 6 and 34 — no cumulative burst-event budget rule appears). The 5-event value is FishFlow-author engineering-convention synthesis. Subtask 23 should reclassify `source` from `Castro-Santos-2005` to `engineering-convention` with a source_note explaining the heuristic basis (Bell-1991's per-pool travel time 2.5–4 min × pools-in-fishway ≈ cumulative-burst-event count, with anaerobic-recovery cycle considerations).

See `physiology_principles.md` §4 for the full verified accounting + side-by-side comparison table of FishFlow values vs Bell-1991 Exhibit A ranges.

### Implication for FishFlow

- The four-mode taxonomy is the *structural* basis for FishFlow's velocity thresholds; the specific *numerical* anchors warrant source verification (Castro-Santos-2005 attribution gap; Bell-1991 not locally verified).
- The mode boundaries scale with body length / mass — see `physiology_principles.md` §1 (body-length scaling) and §4 (anaerobic capacity) for the underlying physics.
- A future capability is **temperature-dependent velocity adjustment**: sustained-swim capacity drops 30–50% above 18 °C (general salmonid physiology). The current FishFlow thresholds assume ~10 °C migration temperature — explicit limitation noted in `knowledge/species/chinook/adult/design_guidance.md`.

---

## 2. Anaerobic energy budget

Burst-swim physiology is bounded by anaerobic glycogen reserves: a fish can swim above U_crit for limited duration, set by glycogen depletion rate. After a burst, recovery requires aerobic glycogen replenishment.

### Body-mass-dependent burst capacity

The general teleost-physiology pattern is that burst-swim duration scales as **mass^0.4 to mass^0.7** (allometric exponent species-dependent). At a given % above U_crit, larger fish have proportionally more burst capacity per event than smaller fish. For chinook:

- Adult mass ≈ 11 kg (FishFlow `size_assumptions.weight_kg.typical = 11`)
- Juvenile mass ≈ 0.05 kg (typical smolt 100 mm fish; not in FishFlow's juvenile size_assumptions but inferable from FL via ~10⁻⁵ × FL_mm³)
- Mass ratio ≈ 220×; capacity ratio ≈ mass^0.5 → ~15×

This 15× capacity ratio is consistent with the "~5 burst events for adults" budget (FishFlow's `fishway_traversal_burst_count_max = 5`) being substantially larger than what a juvenile could survive — juveniles in FishFlow currently have NO burst-event budget rule, possibly because juvenile passage is downstream-only (gravity-assisted) so cumulative burst exhaustion isn't the binding biological constraint.

### Recovery time between bursts

General salmonid physiology: 5–15 minutes of pool-resting is needed to fully replenish anaerobic capacity after a burst. The exact recovery duration is species- and condition-dependent (water temperature, fish condition, prior depletion). For fishway design, this couples with the resting-pool velocity criterion: pool velocities low enough to allow passive holding (`design_max_in_pool ≤ 0.30 m/s`, NMFS-2023 §5.9.2.3.3 anchor — see subtask 18) are the operational requirement that lets the per-burst recovery actually occur. If pool velocities exceed the resting threshold, recovery is incomplete and the per-event budget effectively shrinks.

### Cumulative-burst-event budget for fishway traversal

FishFlow's `fishway_traversal_burst_count_max = 5` for adult chinook is the cumulative-event budget rule. The reasoning: an adult chinook entering a fishway with full anaerobic reserves can sustain ~5 sequential burst events (each requiring full recovery in the pool between) before exhaustion. Designs requiring more than 5 burst events sequentially risk fall-back / exhaustion / death.

**Source-attribution status**: this rule is currently cited as `Castro-Santos-2005` with confidence: medium. Per the abstract verification above, the 5-event budget is NOT a Castro-Santos-2005 finding (the paper develops a distance-maximizing model for single attempts, not cumulative-event exhaustion). The 5-event number is likely a FishFlow-author synthesis from general salmonid physiology + engineering convention. Subtask 23 should verify against an alternative source.

### Implication for FishFlow

- The cumulative-burst-event budget is the rule that *couples* per-obstacle and traversal-scale physiology. Single-velocity burst-threshold checks (`burst_swim_max ≤ 6.7 m/s`) capture only the per-event check; the budget rule captures cumulative feasibility. Both rules should fire correctly; the budget rule is the rich consumer.
- **Pool-resting and burst-budget are coupled** (also noted in `physiology_principles.md` §4): if `design_max_in_pool` fails (pool velocities too high for passive holding), recovery is incomplete and the effective burst budget shrinks. The verdict engine doesn't currently model this coupling — both rules fire independently. A future biology subtask could introduce a "pool-recovery-adjusted burst budget" derived rule.
- **Body-mass-dependent burst capacity** (mass^0.5-ish scaling) implies juveniles have ~1/15 the per-event burst capacity of adults. Combined with their downstream-passage gravity assist, juveniles' passage envelope is fundamentally different from adults' — which is why FishFlow's juvenile thresholds focus on velocity / TKE / shear (per-encounter survival) rather than energy budget.

---

## 3. Velocity-detection and attraction physiology

Adult salmonid attraction to a fishway entrance is mediated by lateral-line and visual detection of velocity gradients. The physiology of velocity-gradient sensing is what FishFlow's `attraction_flow_min` rule (subtask 16) is trying to express.

### The slot-jet attraction signal

NMFS-2023 §5.2.2.5 specifies that fishway entrance jets should be 2.4–3.0 m/s (the engineering design target). Adults home in on this jet because:

1. **Lateral-line gradient detection**: the velocity gradient at the jet edge (where high-V slot jet meets low-V tailwater) is detectable at distances scaling with body length. Adult chinook (FL ≈ 850 mm) detect gradients at ~10× their body length under good conditions (general salmonid mechanosensation; not directly verified in subtask 22 — see `physiology_principles.md` §5).
2. **Visual gradient detection**: in clear water during daylight, adults visually orient to flow boundaries (turbulent vs laminar regions). This is sensory-modality-redundant with lateral-line detection.
3. **Behavioral choice**: adults choose to swim against the strongest current cue at the entrance (rheotaxis). The attraction signal must be strong enough to dominate over auxiliary water sources or false-attraction flows.

### Why subtask 16's rule shape change made biological sense

The original FishFlow `attraction_flow_min ≥ 1.2 m/s` (entrance.velocity_magnitude.mean) rule was a "fish must detect" velocity expressed as a zone-mean. Subtask 16 changed this to `entrance.velocity_magnitude.p95 ≥ 2.0 m/s` (anchored to Bell-1991 adult sustained_swim_max). The biological rationale:

- **Adults home in on the high-velocity slot jet**, not the cross-section mean. The mean dilutes through recirculation zones; the p95 captures the actual jet strength that adults navigate to. (Subtask 16's design-space conflict resolution.)
- **Sustained-swim-strength is the lower-bound jet strength** for adult attraction: below sustained-swim velocity (Bell-1991: 2.0 m/s adult), adults can't hold against the jet to find the entrance. The 2.0 m/s anchor is the "detectable jet" velocity, not the design-target jet (which is 2.4–3.0 m/s per NMFS-2023).

Subtask 19 further refined this to `rule_kind: feature_predicate` — requiring a *coherent jet feature* (≥ 0.5 × slot cross-section area, overlapping the entrance zone) with p95 ≥ 2.0 m/s. The feature_predicate shape captures the additional biological requirement that the jet must be a contiguous stream (not scattered fast cells) for adults to detect and lock onto.

### Lateral-line-sensing range scales with body length

The lateral-line system's detection range for velocity gradients scales with body length: longer fish detect gradients farther from their body. The exact scaling (linear in L? sub-linear?) is not directly verified in subtask 22's reading — see `physiology_principles.md` §5 (Lateral line, mechanosensation, and the time-domain dimension) for the underlying principles.

### Future biology extension

Subtask 19a's `attraction_flow_min._future_biology_extension` cataloged three deferred biology factors: lateral-line detection range, search-behavior radius, velocity-gradient sensitivity. These would refine the jet-validity criterion beyond pure spatial coherence (the current engineering area_factor) to a biology-aware filter that accounts for how far adults can sense the jet, how far they search before giving up, and how sharp the jet edge needs to be for clean lateral-line detection. Out of scope for subtasks 23 / 24; future biology subtask when chinook-specific lateral-line / search-behavior data is sourced.

### Implication for FishFlow

- Subtask 16's rule-shape change (mean → p95) and subtask 19's rule-kind change (zone-aggregate → feature_predicate) both moved `attraction_flow_min` toward biology-faithful framings. The 2.0 m/s anchor is sourced (Bell-1991 sustained_swim_max); the rule shape captures jet-coherence; the feature_predicate captures spatial-association with the entrance zone.
- The **engineering-convention area_factor (0.5 × slot cross-section)** is a stable engineering-defensible filter that subtask 23 can keep. Refinement to biology-aware factors waits for chinook-specific sensing data — explicitly cataloged in the `_future_biology_extension` stub.
- **No subtask 23 revision needed** for `attraction_flow_min`'s value or core rule shape; the post-subtask-19a/19b state is biology-faithful given current sourcing. The rule's interaction with the rest of the velocity ladder (sustained / U_crit / burst / attraction-jet) is what subtask 23's wider review covers.

---

## 4. Cross-references

This file deliberately stays focused on swim-physiology specifics. For underlying scaling laws, Reynolds-regime considerations, vortex-body-length ratios, and lateral-line / mechanosensation principles, see:

- **`knowledge/species/general/physiology_principles.md` §1 — Body-length scaling laws**: lateral-line resolution, turning radius, vortex sensitivity all scale with FL.
- **`physiology_principles.md` §2 — Reynolds-number regimes**: cross-regime transfer of laboratory data to fishway-passage regimes.
- **`physiology_principles.md` §3 — Vortex–body-length ratio**: Tritico-Cotel-2010's 76% finding; the empirical anchor for subtask 24's eddy-size rule.
- **`physiology_principles.md` §4 — Anaerobic-capacity model**: glycogen depletion, recovery, cumulative-burst-event budget. The detailed source-attribution review is there.
- **`physiology_principles.md` §5 — Lateral line, mechanosensation, time-domain**: frequency response, response latency, IPOS Periodicity / Orientation gaps.

For source-review carry-forward (which sources have been verified, which have verification gaps), see `knowledge/species/general/turbulence_research_notes.md`.

For production threshold values, see `knowledge/species/chinook/{adult,juvenile}/thresholds.json`.

For the bibliography of cited primary sources, see `docs/sources.md`.
