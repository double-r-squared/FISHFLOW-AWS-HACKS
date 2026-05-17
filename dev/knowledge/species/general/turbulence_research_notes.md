# Turbulence-tolerance research notes — interim home

Living document that consolidates what FishFlow's biology layer knows (and doesn't know) about how salmonids respond to turbulence. Carry-forward home for source-review findings between formal threshold revisions. Future biology-specialist subtasks consume this file as priming context when refining the turbulence thresholds — and add to it when new sources land.

This file is **research notes**, not a production rule registry. The production rule values live in `knowledge/species/<species>/<life_stage>/thresholds.json` and are validated by the verdict engine. This file documents *why* those values are what they are, what's uncertain, and what experimental data would tighten them.

## Why this exists (origin)

Subtask 20 (2026-05-06, see `subtasks/20_vorticity_threshold_review.md`) reviewed the adult chinook `vorticity_threshold_per_s = 8.0 s⁻¹` value against the cited Lacey-2012 source and concluded: the source attribution was an over-claim. Lacey-2012 is a framework / synthesis paper (the IPOS taxonomy: Intensity, Periodicity, Orientation, Scale) and does NOT codify a chinook adult vorticity-disorientation threshold. The 8.0 s⁻¹ value is a FishFlow-author synthesis from Tritico-2007's Huron-River in-situ vorticity max (≈ 9 s⁻¹) minus an engineering safety margin. The source field was correctly reclassified to `engineering-convention` with confidence: low.

Subtask 20 left several follow-up gaps:

1. **Juvenile `vorticity_threshold_per_s = 5.0 s⁻¹`** has the same source-attribution problem (Lacey-2012 doesn't quantify juvenile vorticity tolerance either; the 5.0 is a parallel synthesis). Coordinated reclassification deferred per subtask 20's out-of-scope rule.
2. **Other Lacey-2012-sourced thresholds**: `tke_tolerable_max = 0.20 m²/s²` (adult), `tke_disorienting_max = 0.05 m²/s²` (juvenile), `eddy_size_problematic_m` ranges for both species — none individually source-reviewed yet; the same review pattern should apply.
3. **Webb & Cotel (2010) verification gap**: the journal PDF supplied during subtask 20 was XRef-corrupted; couldn't be read. This paper is the most likely candidate to actually contain quantitative chinook adult vorticity tolerance — clean copy needed.
4. **No chinook-specific lateral-line / mechanosensation data** in any source we've reviewed. Salmonid physiology research is needed to even know whether the qualitative "larger fish tolerate higher vorticity" claim holds quantitatively for adult chinook.

This file is the carry-forward landing for additions / refinements between subtasks. Convention: each subtask that touches turbulence physiology adds a dated section here, citing the sources it consulted and the gaps it didn't close. The cumulative file becomes the priming context for the next subtask.

## What we know (post-subtask 20, 2026-05-06)

### Vorticity (`vorticity_threshold_per_s`)

**Adult chinook**: 8.0 s⁻¹, source: engineering-convention, confidence: low.

- The qualitative biology principle is sound: rotational fluid structures with sufficient angular velocity disorient fish (Tritico & Cotel 2010 demonstrated this on creek chub; Lacey-2012 generalises it). Fish with larger bodies integrate over smaller-scale rotations and tolerate higher vorticity magnitudes.
- The numerical anchor (8.0 s⁻¹) reflects engineering judgment, not direct measurement: ≈ 9 s⁻¹ Tritico-2007 Huron-River in-situ max minus safety margin. The Huron measurement is a *maximum field observation*, not a *fish-tolerance threshold* — the equivalence is structural rather than biological.
- Tritico-Cotel-2010's actual quantitative threshold for creek chub stability spills is **eddy diameter ≥ 76% of fish body length**, NOT a vorticity-magnitude number. This is a fundamentally different rule shape than what FishFlow's verdict engine uses. Whether eddy-diameter-relative-to-body-length is the right shape for adult chinook (which would push toward an `eddy_size_problematic_m`-style rule rather than vorticity magnitude) is an open question.

**Juvenile chinook**: 5.0 s⁻¹, source: Lacey-2012, confidence: low. Same source-attribution problem as adult; coordinated reclassification queued.

### Turbulent kinetic energy (`tke_tolerable_max`, `tke_disorienting_max`)

**Adult chinook**: `tke_tolerable_max = 0.20 m²/s²`, source: Lacey-2012, confidence: low-medium.
**Juvenile chinook**: `tke_disorienting_max = 0.05 m²/s²`, source: Lacey-2012, confidence: low-medium.

Lacey-2012's TKE discussion is more substantive than the vorticity discussion (TKE is the primary intensity metric the IPOS framework foregrounds), but the specific 0.20 / 0.05 values weren't verified in subtask 20's source review pass. Pending: re-read Lacey-2012 sections on TKE quantification + Smith et al. (2005, 2006) cited there for the underlying juvenile rainbow trout experiments + cross-check against any chinook-specific data.

### Eddy size (`eddy_size_problematic_m`)

**Adult chinook**: 0.4–1.0 m range, source: Lacey-2012, confidence: medium, `_placeholder_note`: "TODO REMOVE: Eddy size detection not yet implemented. Do not cite or invent values."
**Juvenile chinook**: 0.05–0.15 m range, source: Lacey-2012, confidence: medium, with same placeholder note.

The `_placeholder_note` flags that the metric extractor doesn't currently compute eddy size — so the threshold doesn't actually score the verdict (surfaces in `unassessed_thresholds`). Whether the ranges (0.4–1.0 m for adults, 0.05–0.15 m for juveniles) are direct Lacey-2012 quotes vs FishFlow-author syntheses parallel to the vorticity case is unverified — pending source review.

The body-length-relative framing (eddies sized to fish length most affect navigation; smaller swims through, larger swims with) IS supported by Tritico-Cotel-2010's 76%-of-body-length finding. The numerical ranges may be derivable from typical adult / juvenile chinook fork lengths × body-length-relative scaling.

## Open research questions

### 1. Is vorticity magnitude the right metric for adult chinook disorientation?

The current rule shape (`vfat:8.0`, fail when > 10% of cells exceed 8.0 s⁻¹) is a per-cell vorticity-magnitude comparison. Tritico-Cotel-2010's actual finding was that **eddy diameter** (not vorticity magnitude alone) drives stability spills. The IPOS framework treats vorticity as one of *four* turbulence-intensity metrics — and the Scale dimension (eddy size) is independent. Possible reframing:

- Replace `vorticity_threshold_per_s` with `eddy_size_problematic_m`-style detection (already in thresholds.json but unimplemented). Engine extension to detect connected vortical structures + measure their characteristic diameter.
- Keep both — vorticity-magnitude as one filter, eddy-diameter as another, fail when *both* are exceeded (combined predicate).
- Replace per-cell vorticity check with feature-aware vortex detection (parallel to subtask 19's pocket / jet detection).

This is a rule-shape question that requires explicit Nate authorization to pursue.

### 2. What's the actual species-size scaling of vorticity tolerance?

The qualitative claim "larger fish tolerate higher vorticity" appears in Lacey-2012 but isn't quantified. Candidate scaling laws:
- Linear in fork length: `tolerance ∝ L`. Implies adult (≈850 mm) tolerance ≈ 8.5 × juvenile (≈100 mm) tolerance. FishFlow's current 8.0 / 5.0 split (1.6×) is far below this.
- Reynolds-based: `tolerance ∝ L × U_swim`. Larger fish swim faster, so this is super-linear in fork length.
- Body-length-relative eddy-size (Tritico-Cotel-2010 framing): tolerance threshold is at eddy diameter ≈ 76% of L. For chinook, juvenile L ≈ 0.1 m → critical eddy ≈ 76 mm; adult L ≈ 0.85 m → critical eddy ≈ 0.65 m. This matches FishFlow's current `eddy_size_problematic_m` ranges in spirit, but the numbers don't quite line up (juvenile range 0.05–0.15 m centred on ≈ 0.1 m vs the 76% × 100 mm = 76 mm derivation).

A tighter scaling law would let FishFlow auto-derive species/size-specific vorticity (or eddy-size) thresholds from `size_assumptions.fork_length_mm` rather than maintaining each species/life-stage threshold by hand.

### 3. Does the lateral line vs vision sensory split affect tolerance?

Liao-2007 emphasises that fish use lateral line + vision in a multi-modal way to negotiate complex flows. Lateral-line ablation experiments (Coombs & Montgomery 1999, Engelmann et al. 2000) suggest that lateral-line-blocked fish have substantially reduced ability to maintain station in turbulent flows. For fish-passage assessment, this matters because:
- In daylight, vision dominates → vorticity tolerance is higher (vision compensates for lateral-line confusion)
- At night or in turbid water, lateral line dominates → vorticity tolerance drops
- The current FishFlow threshold doesn't distinguish these regimes — it's a single value across all conditions

A future "operational-condition-aware threshold" (similar to how `_future_biology_extension` on `attraction_flow_min` catalogs lateral-line / search-behavior factors for the jet rule) could split vorticity tolerance by daylight / turbidity.

### 4. Are there chinook-specific (or even Pacific-salmonid-specific) vorticity tolerance data?

Most cited experimental work is on:
- Creek chub (Tritico-Cotel-2010) — non-salmonid cyprinid
- Rainbow trout (Smith et al. 2005 cited in Lacey-2012 for TKE) — salmonid but different species
- Bluegill sunfish (Liao-2004 vortex capture work) — non-salmonid
- Brown trout (qualitative claims in various sources) — salmonid but different population dynamics

Chinook-specific lab work appears thin in the open literature. Field data from Columbia/Snake passage facilities may exist in NMFS / USACE / BPA technical reports — these aren't peer-reviewed but are the most likely source of chinook-relevant numbers.

### 5. Kármán-gait Reynolds-number range (Liao-2007; structural lens added by subtask 55)

Liao-2007 (`knowledge/species/general/rstb20072082.pdf`, line 796–797) explicitly bounds the Kármán-gait regime: 300 < Re < 150,000. The salmonid eddy-positive-impact framework (R = 0.15L–0.25L per Webb-Cotel-2010 § 4) was tested in this Re range. Chinook fishway-slot regimes:

- Adult chinook in fishway slot: Re ≈ 1.7 × 10⁶ — **above** the Kármán-gait upper bound. Whether the eddy-positive-impact framework transfers at Re an order of magnitude above the validated range is open. (Webb-Cotel-2010 / Tritico-Cotel-2010 implicitly assume scale-invariance; not verified for the high-Re extreme.)
- Juvenile chinook in fishway slot: Re ≈ 7.5 × 10⁴ — **within** the Kármán-gait validated range. The eddy framework should apply directly.

Subtask 54 surfaced this as a cross-species structural confirmation: at minimum, the framework is biologically applicable to juveniles in fishway flows; the adult-chinook extrapolation carries Re-range risk. Future Webb-Cotel-2010 verification (or a high-Re lab study on adult salmonids) would close the gap.

### 5. Population-specific factors

Chinook DPS variation (Sacramento winter-run, Snake fall-run, Puget Sound, etc.) may affect vorticity tolerance via body-size variation, ocean-residence-derived condition, or migration motivation differences. The current FishFlow thresholds.json uses `fork_length_mm.typical = 850` as the species-level anchor; population-specific overrides aren't supported. Whether this matters at screening confidence is an open question.

## Sources to pursue (priority-ordered)

### Tier 1 — directly addresses subtask 20's verification gap

1. **Webb, P.W., & Cotel, A.J. (2010). "Turbulence: does vorticity affect the structure and shape of body and fin propulsion?"** *Integrative and Comparative Biology* 50(6): 1155–1166. — Vorticity-specific review by the field's most-cited author pair on the topic. Most likely candidate to contain adult-class fish vorticity tolerance numbers. The user-supplied journal PDF in this directory was XRef-corrupted; a clean copy is needed (try Wiley/Oxford direct, ResearchGate, or arXiv preprint mirror).

### Tier 2 — TKE and eddy-size source review (parallel to subtask 20's vorticity work)

2. **Smith, D.L., Brannon, E.L., & Odeh, M. (2005). "Response of juvenile rainbow trout to turbulence produced by prismatoidal shapes."** *Transactions of the American Fisheries Society* 134: 741–753. — Lacey-2012 cites this for juvenile rainbow trout TKE response. Underlying experimental data for the 0.05 m²/s² juvenile `tke_disorienting_max`. Salmonid (close to chinook) but rainbow trout, not chinook.
3. **Smith, D.L., Brannon, E.L., Shafii, B., & Odeh, M. (2006). "Use of the average and fluctuating velocity components for estimation of volitional rainbow trout density."** *Transactions of the American Fisheries Society* 135: 431–441. — Companion to Smith-2005, more focused on density/spatial-preference data.

### Tier 3 — broader salmonid physiology context

4. **Coombs, S., & Montgomery, J. (1999). "The enigmatic lateral line system."** In *Comparative Hearing: Fish and Amphibians* (Springer Handbook of Auditory Research). — Lateral-line review; baseline reference for sensory-modality questions in question 3 above.
5. **Engelmann, J., Hanke, W., Mogdans, J., & Bleckmann, H. (2000). "Hydrodynamic stimuli and the fish lateral line."** *Nature* 408: 51–52. — Quantitative lateral-line response to flow perturbation.
6. **Liao, J.C., Beal, D.N., Lauder, G.V., Triantafyllou, M.S. (2003a). "Fish exploiting vortices decrease muscle activity."** *Science* 302: 1566–1569. — Karman gait original paper. Body-size-relative-to-eddy data.

### Tier 4 — Pacific salmonid passage context

7. **NMFS / USACE / BPA technical reports on Columbia/Snake fish passage facility hydraulics.** Not peer-reviewed but the most likely source of chinook-relevant in-situ vorticity / TKE / eddy-size measurements. Search BPA fisheries-engineering reports archive + Bonneville Power Administration's `Passage Tools and Habitat Analysis` series. Confidence calibration: these will likely be agency reports rather than peer-reviewed papers, so cite as `engineering-convention` with explicit "Used by" notation.
8. **Castro-Santos, T., Cotel, A., & Webb, P.W. (2009). "Fishway evaluations for better bioengineering: an integrative approach."** Proposed seven fish passage research questions — Lacey-2012 cites this for the framing motivation. Intersection of biology + engineering perspectives. Already partly used in FishFlow's `burst_swim_max` adult value (cited as Castro-Santos-2005 there); 2009 paper is broader.

## Convention for evolving this file

This file is the cumulative carry-forward for between-subtask salmonid-turbulence physiology context. Each subtask that touches it should:

1. Add a dated section under "What we know" or "Open research questions" (whichever applies) documenting what new sources were consulted and what gaps were closed.
2. Update "Sources to pursue" — add new candidates surfaced; mark obtained sources with checkmarks; remove sources that turned out to be irrelevant.
3. NOT use this file as a primary source citation in `thresholds.json`. Production thresholds cite primary literature (NMFS-2023, Bell-1991, Lacey-2012, etc.) per `docs/sources.md`. This file is a synthesis / planning document; threshold values must always trace back to primary sources.

When research questions in this file mature into actionable threshold revisions, they get promoted to formal biology-specialist subtasks. The corresponding section here updates with a "Status: addressed in subtask <NN>" marker.

## Status / when to revisit

Next concrete trigger for a research-only subtask consuming this file:

- **Webb-Cotel-2010 obtained**: clean copy lets us close the subtask-20 verification gap. Likely lifts the adult vorticity attribution from `engineering-convention` back to a sourced citation.
- **Paid pipeline run reveals vorticity is a binding constraint**: if the chamfered 2-pool feasibility's marginal vorticity (+3.79%) becomes a primary failure mode at lower Q in the pending paid rerun (`adult_feasibility_probe_q075`), the rule's calibration becomes higher-priority.
- **Fisheries biologist consults**: external review of the current attributions; would meaningfully change the priority of the questions above.
- **A chinook-specific PIV / lateral-line study lands** (lit-watch); upgrades several thresholds at once.

Until then, the current `engineering-convention` + `confidence: low` calibration on adult vorticity is the responsible interim posture, and the open questions above wait.

---

## Subtask 22 update (2026-05-07): physiology-principles knowledge layer landed

Subtask 22 (physiology_principles.md + swim_performance_principles.md) landed in `knowledge/species/general/`. This research-notes file is no longer the only home for between-subtask physiology context — the principle files are the durable reference; this file is the *running source-review carry-forward*. Convention going forward:

- **Primary research / scaling-law claims** live in `physiology_principles.md` and `swim_performance_principles.md`. Those files are durable reference material that subtask 23 + 24 + future biology subtasks consume as priming context.
- **This file** continues as the running carry-forward of source-review status (which sources verified, which have gaps), open research questions, and triggers for the next subtask.

### What landed in subtask 22

- `physiology_principles.md` (~2400 words): five sections covering body-length scaling, Reynolds-number regimes, vortex-body-length ratio, anaerobic capacity, lateral line / mechanosensation. Each has an "Implication for FishFlow" subsection that subtask 23 will consume.
- `swim_performance_principles.md` (~1100 words): four sections on swim-mode taxonomy, anaerobic energy budget, velocity-detection / attraction physiology, cross-references.
- Substantial deeper reads of Lacey-2012 (full paper now), Tritico-Cotel-2010 (full results + discussion now), Liao-2007 (biomechanics body now), and Castro-Santos-2005 (abstract via WebFetch).

### Source-review delta (subtask 22 additions)

**Tritico-Cotel-2010 quantitative findings** (now verified directly from PDF, beyond the abstract subtask 20 had):
- 95th-percentile eddy diameter at spill onset: 9.3 cm = **76% of fish body length** (12.2 cm creek chub).
- 95th-percentile vorticity at spill events: **7.4 s⁻¹** (large-edge regime, U_bar = 27.7 cm/s; creek chub).
- Eddy orientation: large-horizontal cylinders → 77 spills; large-vertical → 31 spills (~2.5× orientation factor).
- Ucrit reduction: 22% (large-horizontal), 10% (small-horizontal).
- Spill biomechanics: response latency 123 ± 19 ms; full spill+recovery 410–510 ms.
- See `physiology_principles.md` §3 for the full quantitative summary.

**Liao-2007 biomechanics body** (now verified directly):
- 10 cm rainbow trout in turbulent flow: body amplitude 0.32 BL vs 0.02 BL steady (16× larger); wavelength 4 BL vs 1.2 BL steady (3.3× longer). Substantial biomechanical work to maintain station in turbulence (a salmonid, fig 1).
- Vortex capture (Karman gait, Liao-2003a/b) is demonstrated on rainbow trout behind a 50%-body-length D-section cylinder. Salmonids interact with eddies of body-length-comparable scale.
- Webb-2004 (cited via Liao-2007 §2): perturbation-direction sensitivity — pitching > yawing > rolling correction difficulty. Rolling can be passively corrected (body-shape compliance + fin orientation); pitching requires active force generation.
- See `physiology_principles.md` §1 (lateral-line scaling), §3 (vortex-body ratio), §5 (direction-dependent stability).

**Castro-Santos-2005 — full-paper verification (CLOSED, 2026-05-07)**:
- Local PDF now at `knowledge/species/general/TedCastroSantosJEB2005.pdf` (uploaded by Nate after the abstract-only finding); full paper read. Verification finding **CONFIRMED AND SHARPENED**.
- Study species: American shad, alewife, blueback herring, striped bass, walleye, white sucker — **all non-salmonid**, NOT chinook. Six species, FL 217–580 mm, tested at flume velocities 1.5–4.5 m/s.
- **What IS in Castro-Santos-2005** (full-paper verified):
  - The general distance-maximizing analytical framework: lnT = a + bU_s (Eqn 1); U_opt (Eqn 5); U_gopt (Eqn 6); U_fcrit critical-flow velocity (Eqn 8). **This IS Castro-Santos's real contribution** — a transferable framework.
  - Empirical coefficients (Table 2) for the 6 non-salmonid species: U_mp 7.2–10.6 BL/s; b_P −0.39 to −1.00; b_S −0.13 to −0.33.
  - One salmonid reference: figure 1 illustrative example using **Bainbridge-1960 rainbow-trout** (*Oncorhynchus mykiss*) coefficients a=3.73, b=−0.37. Castro-Santos cites this from Bainbridge 1960 (table 10.1 in Videler 1993); the paper itself flags (p.422) that the predicted distance-maximizing speed (2.8 BL/s) is below the swim-speed range Bainbridge measured the coefficients in.
  - Methodological critique of traditional U_crit / Brett-coercive measurements (p.430); Castro-Santos prefers volitional U_mp (max prolonged speed).
  - Fishway-design implication (p.431): "*This could be appropriate for leaping species like salmon...*" — Castro-Santos himself flags salmon as a *plausible* application target, not tested.
- **What is NOT in Castro-Santos-2005** (definitively, full-paper verified):
  - Adult chinook burst velocity 6.7 m/s.
  - Adult chinook U_crit 3.5 m/s.
  - 5-burst-event budget (no cumulative-event exhaustion model anywhere in the paper).
  - Mass^0.4 anaerobic-capacity scaling (no allometric exponent presented or referenced).
- **The likely real attribution chain** (sources cited in Castro-Santos-2005's reference list, NOT directly read by subtask 22):
  - **Brett-1964** ("The respiratory metabolism and swimming performance of young sockeye salmon", J. Fish. Res. Bd. Canada 21: 1183–1226).
  - **Brett-1965** ("The swimming energetics of salmon", Sci. Am. 213: 80–85).
  - **Bainbridge-1960** ("Speed and stamina in three fish", J. Exp. Biol. 37: 129–153).
  - **Bell-1991** USACE handbook — likely the engineering-convention 5-event budget source.
- **Subtask 23 implication** (now sharpened): the Castro-Santos-2005 *framework* citation IS legitimately usable when subtask 23 or 24 applies the U_opt / U_fcrit / lnT-as-bU_s machinery. The *specific chinook values* attribution must move to Brett-1964/1965 (chinook-applicable salmonid physiology, with the priming-file constraint of needing to read the abstract first) or reclassify to engineering-convention with source_note citing the chain. See `physiology_principles.md` §4 for the full accounting.

### Open research questions — status updates

The five open questions above (q1–q5) now have sharper framings post-subtask-22:

- **q1 (vorticity-magnitude vs eddy-diameter rule shape)**: Tritico-Cotel-2010's 76%-of-body-length finding is now the empirical anchor. Subtask 24 will introduce the eddy-size rule as engine-consumed. Subtask 23 decides whether to keep `vorticity_threshold_per_s` alongside the new rule (defense-in-depth) or replace it.
- **q2 (species-size scaling)**: physiology-principle-derived. Linear-L scaling implies adult/juvenile vorticity ratio ~5.7×; sub-linear scaling ~2.4×; current ratio is 1.6×. Subtask 23 picks a defensible scaling law and revises.
- **q3 (lateral-line vs vision sensory split)**: documented as `_future_biology_extension`-style capability; not in subtask 23/24 scope. Future biology subtask when chinook-specific lateral-line sensing data is sourced.
- **q4 (chinook-specific data)**: still a gap. Reading Liao-2007 + Tritico-Cotel-2010 deeply confirmed the literature is dominated by creek-chub / rainbow-trout / bluegill data. Pacific Northwest agency reports (NMFS / USACE / BPA) remain the most likely source — future research subtask.
- **q5 (population-specific factors)**: still out of scope for the current sprint. Future capability when multi-population thresholds are introduced.

### Sources to pursue — status updates

- **Tier 1 — Webb-Cotel-2010**: still verification-pending (XRef-corrupted PDF). Future biology subtask should obtain a clean copy.
- **Tier 2 — Smith-2005, Smith-2006**: still pending. Subtask 23 may need these for TKE-threshold attribution review (parallel to vorticity work).
- **Tier 3 — Lacey-2012, Tritico-Cotel-2010, Liao-2007**: ✓ verified directly in subtasks 20 and 22.
- **NEW — Castro-Santos-2005**: ✓ FULL PAPER verified (2026-05-07; user uploaded `TedCastroSantosJEB2005.pdf`). Verification gap CLOSED with sharpened finding: the *framework* (lnT = a + bU_s, U_opt, U_fcrit) is real Castro-Santos contribution and is citable; the *specific chinook values* (6.7 m/s burst, 3.5 m/s U_crit, 5-event budget) are NOT in the paper. Likely real primary sources are Brett-1964/1965 (salmonid-specific) + Bell-1991 (engineering convention).
- **NEW — Brett-1964** (J. Fish. Res. Bd. Canada 21: 1183–1226): ✓ FULL PAPER verified (2026-05-07; user uploaded). **Original source of the U_crit concept** (page 1201). Yearling sockeye, 18 cm; U_crit ≈ 3.65–3.84 BL/s at 10 °C; recovery ~190 min (Table III, NOT abstract's typo "3.2 min"). The 200–300 min "break" in the fatigue curve is the sustained-vs-prolonged transition that Castro-Santos-2005 later formalized. Chinook-adult extrapolation goes through Bell-1991's compilation, not directly.
- **NEW — Brett-1965** (Sci. Am. 213: 80–85): ✓ FULL PAPER verified (2026-05-07; user uploaded). **Body-size scaling**: 8-inch sockeye = 4.1 BL/s; 24-inch sockeye = 2.5 BL/s. Adult chinook (33-inch FL=0.85m) extrapolates to ~2.0 BL/s = 1.7 m/s sustained — close to but below Bell-1991's 2.0 m/s value. Sockeye, not chinook.
- **NEW — Bell-1991** (Fisheries Handbook of Engineering Requirements and Biological Criteria, USACE 3rd ed.): ✓ FULL HANDBOOK verified (2026-05-07; user uploaded with explicit instruction to focus on relevant sections). **Chapter 6 Exhibit A is the actual primary source for FishFlow's adult chinook velocity values** — not Castro-Santos-2005. Adult chinook ranges from Bell's chart: cruising 0–4 ft/s; sustained 4–8 ft/s; darting 8–22 ft/s. FishFlow's `burst_swim_max = 6.7 m/s` = top of darting; `sustained_swim_max = 2.0 m/s` = within sustained; `critical_swim_speed_ucrit = 3.5 m/s` = lower-darting. Bell Chapter 34 page 34.4: resting-pool velocity ≤ 1 fps (the deeper primary source for NMFS-2023 §5.9.2.3.3 used by subtask 18); fishway entrance velocities 4–8 fps. Bell uses three-mode taxonomy (cruising / sustained / darting) matching FishFlow's framework. Bell's compilation draws on 62 references including Paulik & DeLacy 1957/1958 + Brett 1958/1965/1967 + Brett & Glass 1973. Bell does NOT contain a "5 burst events" cumulative budget rule (full-text grep of Chapters 6 and 34 confirmed); FishFlow's `fishway_traversal_burst_count_max = 5` is FishFlow-author engineering-convention synthesis.
- **NEW — Bainbridge-1960** (J. Exp. Biol. 37: 129–153): rainbow-trout coefficients a=3.73, b=−0.37, cited via Castro-Santos-2005 figure 1; **not locally available**. Lower priority now that Bell-1991 verification has closed the chinook-velocity attribution chain — Bainbridge-1960 would be useful for refining the rainbow-trout extrapolation example but isn't blocking.
- **NEW — Bell-1991** (Fisheries Handbook of Engineering Requirements and Biological Criteria, USACE): not locally available. The canonical fish-passage engineering reference; cited heavily across FishFlow's adult thresholds. Should be obtained for subtask 23's source verification (via USACE technical-reports archive).
- **NEW — Webb-2004** (cited via Liao-2007 §2 for response-latency and direction-dependent stability): not locally available. Useful for time-domain (IPOS Periodicity) future capability work.

### Open work catalog for subtask 23 (Phase 2 — apply principles)

Subtask 23's scope (per the sprint plan):

1. **Adult/juvenile vorticity ratio revision**: pick a body-length-scaling law from `physiology_principles.md` §1; apply to `vorticity_threshold_per_s` for both species; maintain `confidence: low` until empirical chinook-specific data arrives.
2. **TKE threshold source review**: parallel to subtask 20's vorticity work but for `tke_tolerable_max` (adult, 0.20 m²/s²) and `tke_disorienting_max` (juvenile, 0.05 m²/s²). Both currently cite Lacey-2012; the same framework-paper-vs-empirical-measurement issue may apply.
3. **Castro-Santos-2005 attribution review**: verify or reclassify the burst / U_crit / burst-budget attributions per the source-attribution gap surfaced above.
4. **Eddy-size threshold value review** (the placeholder ranges 0.4–1.0 m adult / 0.05–0.15 m juvenile vs the 76%-FL anchor that physiology_principles.md §3 derives): center the ranges on the body-length-relative anchor or simplify to a single threshold value.

### Subtask 23 update (2026-05-07): physiology-anchored threshold revisions landed

Subtask 23 (Phase 2 of biology depth sprint) consumed the principles and source-attribution findings from subtask 22 and applied them to the production thresholds.json files. **All revisions are source-attribution and source_note changes — no value changes for engine-consumed thresholds — so all three replay-validation verdicts are byte-identical to the pre-revision baseline.**

**Reattributions** (value unchanged; source string updated):

- Adult `burst_swim_max = 6.7 m/s`: source `Castro-Santos-2005` → **`Bell-1991 §6 Exhibit A p.6.3`**. Castro-Santos-2005 was an over-claim; Bell-1991's chinook darting range 8–22 ft/s (top = 22 ft/s = 6.7 m/s) is the actual primary source.
- Adult `critical_swim_speed_ucrit = 3.5 m/s`: source `Castro-Santos-2005` → **`Bell-1991 §6 Exhibit A p.6.3`**. Same reattribution. The U_crit *concept* originates with Brett-1964 (now locally read); the chinook-applicable value comes from Bell-1991's compilation.
- Adult `sustained_swim_max = 2.0 m/s`: source `Bell-1991` → **`Bell-1991 §6 Exhibit A p.6.3`**. Already correct lineage; just added page reference.
- Adult `attraction_flow_min = 2.0 m/s`: source `Bell-1991` → **`Bell-1991 §6 Exhibit A p.6.3 + §34 p.34.4`**. Added §34 entrance-velocities reference (4–8 fps = 1.2–2.4 m/s) which validates the 2.0 m/s value as also engineering-defensible from the fishway-design side.
- Adult `eddy_size_problematic_m`: source `Lacey-2012` → **`Tritico-Cotel-2010`** + range tightened from 0.4–1.0 m to **0.50–0.85 m** (centered on 76% × adult FL = 0.65 m anchor). Lacey-2012 cites Tritico-Cotel-2010 for the 76%-of-body-length finding; the actual primary source is Tritico-Cotel-2010 (now locally read at `2284.pdf`). The rule retains its `_placeholder_note` because engine consumption is gated on subtask 24.
- Juvenile `sustained_swim_max = 0.46 m/s`: source `Bell-1991` → **`Bell-1991 §6 Exhibit B p.6.4`** (juvenile-fish chart; juvenile chinook extrapolated from juvenile sockeye data).
- Juvenile `burst_swim_max = 2.13 m/s`: source `Bell-1991` → **`Bell-1991 §6 Exhibit B p.6.4`** (extrapolated value at upper end of Bell's juvenile chart).
- Juvenile `eddy_size_problematic_m`: source `Lacey-2012` → **`Tritico-Cotel-2010`** + range tightened from 0.05–0.15 m to **0.045–0.075 m** (centered on 76% × juvenile FL_typical = 0.057 m anchor). Re-regime match is closer for juvenile chinook than for adult (Tritico-Cotel-2010 lab Re ~6×10⁴; juvenile chinook in fishways ~7.5×10⁴), strengthening the transfer-by-analogy.

**Reclassifications** (source moved to engineering-convention with substantive source_note):

- Adult `tke_tolerable_max = 0.20 m²/s²`: source `Lacey-2012` → **`engineering-convention`**. Parallel to subtask 20 vorticity finding. Lacey-2012 doesn't codify chinook-specific TKE values; the 0.20 m²/s² is FishFlow-author synthesis. Source_note documents the reasoning + Smith-2005/2006 as the likely real underlying primary source (not locally available).
- Juvenile `tke_disorienting_max = 0.05 m²/s²`: source `Lacey-2012` → **`engineering-convention`** (parallel to adult).
- Juvenile `vorticity_threshold_per_s = 5.0 s⁻¹`: source `Lacey-2012` → **`engineering-convention`** (parallel to adult subtask 20 reclassification; coordinated update per subtask 23). The 1.6× adult/juvenile ratio is preserved as conservative engineering judgment; source_note documents *Option 3* rationale (vorticity-magnitude scaling weaker than length-keyed scaling).
- Adult `fishway_traversal_burst_count_max = 5`: source `Castro-Santos-2005` → **`engineering-convention`**. Bell-1991 full-text grep confirmed no cumulative-burst-event budget rule exists in the handbook; the 5-event value is FishFlow-author engineering-convention synthesis. Source_note documents the heuristic basis (Brett-1964 ~190 min recovery + Bell §34 per-pool travel time + anaerobic-glycogen cycle).

**Vorticity ratio decision (Option 3, keep both with documented rationale)**: Adult vorticity 8.0 s⁻¹ + juvenile 5.0 s⁻¹ = ratio 1.6×. Body-length scaling principles in `physiology_principles.md` §1 predict 2.4×–5.7× ratio, but vorticity-magnitude (inverse-time quantity) scaling is genuinely weaker than length-keyed scaling — §2 Reynolds-regime considerations further weaken cross-scale transfer of vorticity-magnitude tolerances. The 1.6× ratio is preserved as conservative engineering judgment without empirical chinook-specific anchor. **Future biology-specialist subtask** should obtain Webb-Cotel-2010 (subtask 20 verification gap) or any chinook-specific vorticity-tolerance lab work to recalibrate.

**Replay validation outcomes** (all three byte-identical to baseline):

- **Milestone (chamfered 2-pool feasibility, 082158Z)**: NOT_FISH_FRIENDLY (confidence 0.3); deciding driver `design_max_in_pool` failed -11.44% (pool_body union_mean 0.334 vs threshold 0.30); marginal drivers `design_max_in_slot` +9.56%, `sustained_swim_max` +11.11%, `attraction_flow_min` +9.05%, `vorticity_threshold_per_s` +3.79% (vorticity at +3.79% margin is consistent with subtask 20's reclassification preserving the value 8.0).
- **Adult sad-path (failing-attraction, 004054Z)**: NOT_FISH_FRIENDLY (confidence 0.3); deciding driver `attraction_flow_min` failed -34.83%; `design_max_in_pool` marginal +11.08%.
- **Juvenile non-regression (231750Z)**: NOT_FISH_FRIENDLY (confidence 0.3); deciding driver `sustained_swim_max` failed -13.98% (juvenile, p95 vs whole-domain threshold 0.46).

### Open work catalog for subtask 24 (Phase 3 — new eddy-size rule)

Subtask 24's scope (per the sprint plan):

1. **Engine-consume `eddy_size_problematic_m`**: currently declared in thresholds.json with `_placeholder_note: "TODO REMOVE: Eddy size detection not yet implemented"` — subtask 24 implements detection and dispatch.
2. **Express the rule as body-length-relative**: per `physiology_principles.md` §3, the threshold is `eddy_diameter ≥ 0.76 × fork_length_mm`, with the absolute value derived at engine time from species `size_assumptions`.
3. **Connected-component vorticity-feature detection** in the metric extractor (parallel to subtask 19's pocket / jet detection): identify connected vortical structures + measure characteristic diameter.
4. **Replay validation against the chamfered 2-pool feasibility case**: how does the new rule interact with the existing vorticity rule? Likely both fire on the same flow features but check different physics.

## Subtask 24 update (2026-05-07): eddy-size rule now engine-consumed

The longest-standing engineering-convention placeholder is gone. Tritico-Cotel-2010's 76% × FL spill threshold drives verdicts.

**Algorithm chosen**: Q-criterion (Hunt-Wray-Moin 1988; rotation-dominated cells where `Q = 0.5(||Ω||² − ||S||²) > 0`). The foamPostProcess Q field is read from `mesh.cell_data["Q"]`; PyVista 4-neighbor connectivity over Q>0 cells produces vortex components; bounding-circle diameter classifies each. **Lambda-2 deferred** — Q-criterion produced clean detections without ambiguity on all three replay cases. Vorticity-magnitude was rejected because it conflates pure shear with rotation (a high-shear-low-rotation cell registers high without being a vortex).

**Rule shape**: extends 19b's `feature_predicate` framework with three new pieces:
- New `problematic_eddy` feature_type alongside `low_velocity_pocket` and `high_velocity_jet`
- New `<whole>` zone semantics (no zone-overlap filter — eddies form throughout the domain, and the size filter does the biological scoping)
- New `count_valid` aggregation with `comparator: "<="` against `value: 0` — ANY single problematic-sized eddy fails the rule

The size-filter has a third validity branch `too_large` (slow-rotating background structures the fish swims through, not destabilizing vortices). This is the new biology-faithfulness — not just "eddies smaller than fork-length don't matter" but also "eddies much larger than fork-length are slow background recirculation, not destabilizing vortices."

**Static range vs runtime-derived from fork_length**: subtask 24's open-work catalog (item 2) suggested deriving the threshold at engine time from `size_assumptions.fork_length_mm.typical × 0.76`. The implementation kept the static `[min, max]` range in thresholds.json instead — and that choice has biology rationale: Tritico-Cotel-2010's spill threshold is a probabilistic distribution centered on 76%, not a step function. The `[60% × FL, 100% × FL]` band brackets the threshold as a representative onset rather than a sharp boundary; the upper band acknowledges that eddies somewhat larger than fork-length can still destabilize, while the lower band excludes eddies too small to topple the fish. Deriving at runtime would force a single-value step function.

**Replay outcomes** (all three verdicts remained NOT_FISH_FRIENDLY — already failing on other drivers; subtask 24 added a second failed driver to each):
- Chamfered 2-pool feasibility (082158Z, adult Q=0.806): 39 problematic_eddy components detected, **2 valid** in adult 0.50–0.85 m band, 32 too_large, 5 too_small. Eddy rule fails by -100% (count=2 > 0). The geometry has both a passive-holding-velocity problem AND a destabilizing-vortex problem in the chamfer wake.
- Adult sad-path (004054Z, Q=0.5): 41 components, 2 valid; eddy rule fails by -100%
- Juvenile non-regression (231750Z, Q=0.5): 26 components at the smaller juvenile size band, 2 valid; eddy rule fails by -100%

**Open follow-ups for future biology subtasks**:
- The closing paid validation rerun at Q=0.75 will test whether reducing flow-rate alleviates the eddy problem (expected: probably no — eddy size is geometry-dominated, not flow-rate-dominated; the shadow_verdict already routes feature_predicate rules to `scaling_unreliable`). If the eddy rule still fails at Q=0.75, the design conclusion shifts from "needs lower Q" to "needs geometry revision."
- Render polish (Slate A problematic-eddy outlines in a third color) deferred to Theme B.
- The 2D-depth-averaged Q-criterion is well-defined — `Ω` and `S` reduce cleanly in the 2D approximation. When 3D meshes arrive, the algorithm extends without refactor (PyVista's threshold + connectivity is dimension-agnostic) — future biology subtask should validate against a 3D mesh when one exists.
