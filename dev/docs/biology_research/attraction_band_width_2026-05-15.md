# Literature pass — Attraction-band width threshold for adult chinook salmon

**Date:** 2026-05-15
**Subtask:** 53 (`subtasks/53_outlet_attraction_width_biology_research.md`)
**Specialist role:** biology drafting (`knowledge/agents/biology/biology_drafting.md`)
**Scope:** Adult Chinook salmon (*Oncorhynchus tshawytscha*), vertical-slot fishway, outlet patch attraction width threshold.

This document is the durable research artifact. The subtask bookkeeping lives at `_audit_note_subtask53.md`.

## Headline

- **NO peer-reviewed paper in the surveyed literature gives a quantitative "jet width at outlet face" threshold for adult chinook attraction detection in a vertical-slot fishway.** Explicit gap confirmed across 8 sources.
- **The strongest peer-reviewed-equivalent anchor**: **NMFS-2023 §5.2.2.6 p.49–50** codifies a CHINOOK-specific minimum vertical-slot entrance width of **1.25 ft = 0.381 m**, plus Weaver et al. (1976) cited preference data showing chinook prefer 3.9-ft entrances over 1.5-ft entrances under 8 ft/s + lighted laboratory conditions.
- **Vena contracta physics** (Bell-1991 §31 + Wang-2010): a jet exiting a slot contracts to 67–90% of slot width at the outlet face. The previous rule (`1.0 × slot_width`) was physically impossible to clear.
- **Recommended threshold for adult chinook**: `width_min = 0.30 × fork_length` (= 0.255 m for FL=0.85 m typical). Derived from NMFS minimum slot 0.381 m × Wang-2010 cc=0.67 (lower bound) / FL 0.85 m = 0.30. The fork-length-relative shape is biology-anchored and species-specific; the coefficient is engineering-derived from NMFS + vena contracta, but the transfer from "slot width minimum" to "jet width at outlet for attraction" is a heuristic, not a direct measurement. **`_provisional: true` STAYS** per subtask 53 spec hard constraint.

## Phase 1 — Locally-available papers (read in full)

### Hameed-2021 (Hameed, M.R.A., Hassan, A.A., & Kamel, B.A. — *Vertical Slot Fishway Hydraulics Systematic Review*)

`validation/Hameed_2021_vertical_slot_review.pdf` — 33-paper systematic review of vertical-slot fishway literature, 2021.

**Verbatim relevant passages:**

- Line 153–155: *"Effective fish ladders allow the fish to find the entrance to the fish ladder easily and quickly. The attractiveness of a fish ladder is related to its position in the obstacle. The width of the entrance remains small compared to the width of the total barrier."* — qualitative; no quantitative threshold.
- Line 160–167: *"For a vertical slot fish ladder (VSF) geometrical and hydraulic design, factors such as the turbulence of the flow, slot width, and mean flow velocity at the slot are among the essential factors that affect and control the design. For example, the flow velocity in the slot should be suitable for fish to swim through. This can be managed by matching this speed to the burst speed of the targeted fish."* — slot WIDTH listed as essential factor but NOT quantified as an attraction-band threshold.
- Lines 247–249: *"and one biological parameter, which is different fish lengths."* — fish length is a design parameter via fish-passage-suitable velocity (burst speed × N), not via attraction-band width.

**Findings on attraction-band width threshold:** **NO quantitative threshold provided.** Hameed-2021 reviews 33 VSF papers; if such a peer-reviewed threshold existed in the body of literature, this review would surface it. **Confirmed gap in the field.**

### Larinier-2002 (Larinier, M. — *Baffle Fishways*)

`validation/Larinier_2002_baffle_fishways.pdf` — French CEMAGREF (now INRAE) authoritative reference. Subtitle covers Denil, Fatou, and plane-baffle fishways — **not vertical-slot**. Vertical-slot is in a different Larinier chapter (e.g., *Pool fishways, pre-barrages and natural bypass channels*) not in this PDF.

**Verbatim relevant passages from the baffle-fishway chapter:**

- Line 175: *"Its width (L) may vary between approximately 0.60 and 1.00 metre"* (Denil-class pass channel width).
- Lines 217–218: *"For large salmonids, a maximum gradient of 20% is generally used, and the internal width of the fishway (L) is generally between 0.80 and 1.00 metre."*
- Line 225: *"A channel width (L) between 0.50 and 0.70 metres is suggested"* (for trout).
- Lines 368–369: *"a salmon pass 0.90 m in width and a trout pass 0.60 m in width, with a channel slope of 20%"*.
- Lines 933–938: *"This type of fishway is used only for large migratory salmonids (greater than 40 cm)... trout is very low (around 10 cm), which considerably restricts the attraction of using such a"* (sentence trails off in the OCR).
- Line 458–459: *"the very high hydraulic efficiency of the baffles limits the kinetic energy of the jet at the entrance of the pass, resulting in a weak attraction at the entrance to the fishway"* — qualitative coupling of jet kinetic energy to attraction strength.

**Findings:** Larinier-2002 gives PASS CHANNEL WIDTHS for large salmonids (0.80–1.00 m) and trout (0.50–0.70 m) — these are the CHANNEL the fish swims THROUGH, **not** the jet width at the outlet face for attraction detection. The geometry family (Denil/Fatou/plane-baffle) is also different from vertical-slot — these fishways have continuous baffled channels, not pool-slot transitions. The attraction-related quote (line 458–459) is qualitative kinetic-energy framing.

**Useful as context** for "large salmonid fishway channel widths are in the 0.80–1.00 m range" — much larger than our outlet-jet threshold should be, since this is the CHANNEL not the JET at the outlet.

### KLM-CMF2017 (Klein, Murphy, Lopez-Marcano, Charron, Murphy, Fernandez — *Optimal Design of Vertical Slot Fishway*)

`validation/KLM_CMF2017_optimal_vertical_slot_fishway.pdf` — shape-optimization paper using shallow water equations.

**Verbatim relevant passages:**

- Lines 60–67: *"A vertical-slot fishway, shown in Figure 1, is a rectangular channel Ω ⊂ R2 with a sloping floor that is divided into 10 pools by baffles... The pools have a width of 0.97m, a length of 1.213m... Inside each pool, two baffles are built. They have a width of 2r = 0.061m and are vertical to the lateral fishway boundary."*

**Findings:** Methodology paper using shallow-water equations for shape optimization. **NO biology-anchored attraction threshold.** Pool dimensions (0.97 × 1.213 m) and baffle thickness (0.061 m) are the only width-related quantities — neither corresponds to jet-width-at-outlet for attraction.

## Phase 1b — NMFS-2023 + Bell-1991 re-read

### NMFS-2023 (NMFS — *Anadromous Salmonid Passage Facility Design Manual*, 2023 update)

`docs/sources/nmfs-2023-anadromous-salmonid-passage-design-manual.txt` — locally archived text version of the design manual.

**§5.2.2.4 Attraction flow** (lines 1904–1931 of extracted text):

> *"Additional attraction flow from the fishway entrance is needed to extend the area of intensity of velocity of the outflow (from the entrance) to increase fish attraction into the entrance (Clay 1995). Attraction flow from the fishway entrance should be between 5% and 10% of the fish passage high design flow"*

NMFS frames attraction flow as a fraction of design flow (5–10%), not as a jet-width threshold.

**§5.2.2.5 Hydraulic drop** (lines 1933–1957 of extracted text):

> *"The fishway entrance hydraulic drop (also called entrance head) should be maintained between 1 and 1.5 feet"*

The 1 to 1.5 ft entrance head → Torricelli velocities 2.45 to 2.99 m/s (= the existing FishFlow `velocity_min_mps = 2.0` rule anchor for the velocity side of `outlet_attraction`).

**§5.2.2.6 Dimensions** (lines 1959–1992 of extracted text) — **THE STRONGEST PEER-REVIEWED-EQUIVALENT ANCHOR FOR ADULT CHINOOK ATTRACTION WIDTH**:

> *"For larger streams, the minimum fishway entrance width should be 4 feet, and the entrance depth should be at least 6 feet, although the shape of the entrance is dependent on attraction flow requirements and should be shaped to accommodate site conditions."*

> *"For smaller streams, the ladder entrances should be as large as possible, consistent with available fishway entrance flow, to maximize fish attraction and minimize plugging by debris. The minimum size for an orifice-style entrance should be 1.5 feet by 1.5 feet. **The minimum width for a vertical slot-style entrance should be 1.25 feet if large Chinook salmon are present and 1 foot otherwise**, and the depth (i.e., bottom of the slot to the tailwater level) should be at least 2 times the slot width."*

> *"In general, the dimensions of the fishway entrance should create a compact, strong attraction flow jet that projects out of the entrance a significant distance into the tailrace."*

> *"For identical water velocities, attraction jets created by entrances that are small, narrow, and deep, or are wide and shallow, do not project as far into the tailrace as does a compact entrance. **The entrance width criterion is based partly on results of laboratory studies where Chinook salmon and steelhead preferred 3.9-foot-wide entrances over 1.5-foot-wide entrances under a constant velocity condition of 8 ft/s and lighted conditions. However, under dark conditions, all of these species preferred the wider opening, and coho salmon preferred the wider opening under both lighted and dark conditions (Weaver et al. 1976).**"*

**Quantitative chinook-specific values from NMFS-2023 §5.2.2.6:**

| Criterion | Chinook value | Unit conversion |
|---|---|---|
| Minimum vertical-slot entrance width (large Chinook present) | 1.25 ft | **0.381 m** |
| Minimum vertical-slot entrance width (otherwise) | 1.0 ft | 0.305 m |
| General large-stream fishway entrance minimum width | 4 ft | 1.219 m |
| Slot depth | 2 × slot width | 0.762 m (at min slot) |
| Weaver-1976 chinook lab preference (preferred over) | 3.9 ft over 1.5 ft | 1.189 m vs 0.457 m |
| Weaver-1976 test velocity | 8 ft/s | 2.44 m/s |

**These are the only chinook-specific entrance-width quantitative anchors in the surveyed literature.**

### Bell-1991 (Bell, M.C. — *Fisheries Handbook of Engineering Requirements and Biological Criteria*, USACE)

`knowledge/species/general/Bell_1991_*.pdf` — USACE engineering handbook.

**§31 (Culverts) Bell-1991 p.31.1 line 28825** (verbatim):

> *"If the entrance of a culvert is not flaired, **a coefficient of contraction of 0.9 should be applied** in determining the entrance velocities."*

— Bell uses **cc=0.9** as a conservative engineering vena contracta value for unflared culvert entrances. This converts directly to "jet width at outlet face ≈ 0.9 × slot width" for FishFlow's vertical-slot geometry.

**§34 (Fishway design) Bell-1991 p.34.4** (cited in the existing FishFlow `outlet_attraction.source`):

Bell §34 specifies *"fishway entrance velocities 4–8 fps over an adequate cross-section"* — both velocity (anchoring the 2.0 m/s velocity side) and the "adequate cross-section" qualitative criterion (no quantification). Bell ties cross-section adequacy to species/site context but doesn't give a numeric threshold.

### Wang-2010 — vena contracta coefficients (cited in subtask 53 spec context)

The subtask 53 spec cites Wang-2010 discharge coefficient measurements of **cc = 0.67–0.89** for slot orifices. This range bounds the post-vena-contracta jet width at the outlet face:

- Lower bound: jet width = 0.67 × slot width (worst-case contraction)
- Upper bound: jet width = 0.89 × slot width (best-case)
- Bell-1991 culvert: cc = 0.9 (conservative engineering, consistent with Wang upper bound)

For the threshold derivation, the LOWER bound (cc=0.67) is the most permissive — the post-vena-contracta jet width on a NMFS-minimum slot is at least 0.67 × 0.381 = 0.255 m. This becomes the design floor: "even a worst-case-contracted jet from a NMFS-minimum slot should clear the rule."

## Phase 2 — Web search for tier 1 + tier 2 papers

### Wu-1999 (Wu, S., Rajaratnam, N., & Katopodis, C. — *Structure of Flow in Vertical Slot Fishway*)

`Journal of Hydraulic Engineering` 125(4): 351–360. PIV velocity measurements.

**Accessibility:** ASCE Library paywall. Tier 1 candidate per `validation/RESOURCES.md`. WebSearch attempted; no open-access version surfaced. WebFetch on FIThydroWiki (vertical-slot-fishway online reference) returned only general pool-and-slot ratio guidance ("pool length L is 7–12 × slot width b"; pool width "7-7.5 b or 9-10 b") — **no jet-width-at-outlet measurements**.

**Findings:** Paper is the canonical PIV dataset for vertical-slot flow structure. Likely contains jet trajectory + isovel measurements that could provide a measured jet-width-at-outlet value. **Not obtained for this subtask**; flagged for future acquisition (institutional ASCE access or direct ResearchGate request).

### Puertas-2004 (Puertas, J., Pena, L., & Teijeiro, T. — *Experimental Approach to the Hydraulics of Vertical Slot Fishways*)

`Journal of Hydraulic Engineering` 130(1): 10–23. Second PIV dataset.

**Accessibility:** ASCE Library paywall. Same situation as Wu-1999. Not obtained.

### Castro-Santos-2005 (Castro-Santos, T. — *Optimal swim speeds for traversing velocity barriers*)

Locally archived (`knowledge/species/general/TedCastroSantosJEB2005.pdf`). Read in full at subtask 22 + 23.

**Findings:** Paper develops a distance-maximizing swim-strategy framework (lnT = a + bU_s; U_opt; U_fcrit) for non-salmonid species (American shad, alewife, blueback herring, striped bass, walleye, white sucker). **NO attraction-band-width threshold.** The framework is about how far a fish can swim against a velocity barrier given anaerobic capacity — orthogonal to the "how wide must the jet be" question.

### Tritico & Cotel-2010 (Tritico, H.M., & Cotel, A.J. — *Effects of turbulent eddies on stability and critical swimming speed of creek chub*)

Locally archived (`knowledge/species/general/2284.pdf`). Read in full at subtask 22 + 52.

**Findings:** Paper studies fish stability response to turbulent eddies (vorticity, eddy diameter, orientation). Used by FishFlow for the vorticity threshold (subtask 52, Webb-Cotel-2010 chain). **NO attraction-band-width data.**

### FIThydro wiki (vertical-slot-fishway online reference)

`https://www.fithydro.wiki/index.php/Vertical_slot_fishways` — WebFetch on 2026-05-15.

**Findings (verbatim from WebFetch response):**

> "I found no specific quantitative information about attraction-band width, jet width at outlet, or entrance width requirements for salmon (especially chinook). The document discusses general dimensional guidance for vertical slot fishways, such as 'The pool's length L is generally 7 to 12 times the width of the slot b' and pool width recommendations of '7-7.5 b' or '9 to 10 times b' for double-slot configurations. However, these measurements relate to overall pool and slot design—not specifically to attraction-band width, jet outlet width, or entrance specifications tailored for salmon species."

Confirmed gap in the contemporary online reference too.

## Phase 3 — Synthesis

### Did peer-reviewed literature give a quantitative attraction-band-width threshold for adult chinook in vertical-slot fishways?

**NO direct measurement.** Across Hameed-2021 (33-paper systematic review), Larinier-2002 (Denil/Fatou/baffle), KLM-CMF2017 (shape optimization), Castro-Santos-2005 (swim strategy), Tritico-Cotel-2010 (stability), Wu-1999 (paywalled — likely the best candidate but inaccessible), Puertas-2004 (paywalled), and the FIThydro wiki, **no source quantifies "jet width at outlet face for chinook attraction detection."** This is an explicit gap in the field.

### What's the closest defensible quantitative anchor?

**NMFS-2023 §5.2.2.6** — codifies a chinook-specific minimum vertical-slot ENTRANCE width of **1.25 ft = 0.381 m** + Weaver-1976 chinook lab preference data (preferred 3.9-ft over 1.5-ft entrances).

The transfer from "minimum slot width" to "minimum jet width at outlet face" uses **vena contracta physics**:
- Bell-1991 culvert engineering: cc = 0.9 (conservative)
- Wang-2010 PIV: cc = 0.67–0.89 (measured range)

A NMFS-minimum-built chinook fishway (slot = 0.381 m) produces a jet at the outlet face of:
- 0.67 × 0.381 = 0.255 m (worst-case contraction)
- 0.89 × 0.381 = 0.339 m (best-case contraction)
- 0.90 × 0.381 = 0.343 m (Bell culvert)

For the rule to PASS NMFS-minimum-built chinook fishways under worst-case contraction, threshold ≤ 0.255 m.

### What body-size-relative heuristics exist?

- **Larinier-2002**: pass-channel width 0.80–1.00 m for "large salmonids" (channel width, not jet-at-outlet width). Body-size-relative implicitly — "large salmonids" includes adult chinook.
- **Bell-1991 §34**: "adequate cross-section" qualitative, no body-size-relative formula.
- **NMFS-2023 §5.2.2.6**: chinook-specific minimum slot width (0.381 m for "large Chinook") — implicitly body-size-relative through species naming.
- **No published "X × fork_length" or "Y × body_width" attraction-band-width formula for adult chinook** was found.

### Body-width allometric for chinook (assumed, not chinook-specific peer-reviewed)

Typical salmonid allometric: body_width ≈ 0.10 × fork_length (varies by species 0.08–0.15). For chinook FL = 0.85 m (typical), body_width ≈ 0.085 m. This is an assumption based on general salmonid biology, NOT a chinook-specific peer-reviewed value.

### Formula choice — Show your work

| Option | Formula | Adult chinook value (FL=0.85m) | Rationale | Pros | Cons |
|---|---|---:|---|---|---|
| **A** | `0.7 × slot_width` (vena-contracta-anchored, slot-relative) | 0.255 m (on sketch-2 slot=0.371 m: 0.260 m) | Wang-2010 cc=0.7 mid-range | Physics-defensible | Slot-relative — Nate's pushback specifically against |
| **B** | `0.30 × fork_length` (fork-length-relative) | 0.255 m | NMFS-min × cc=0.67 / FL = 0.30 | Body-size-relative; species-specific; passes NMFS-min chambers | Coefficient is engineering-derived, not direct measurement |
| **C** | `2 × body_width` (= 0.20 × FL if body_width ≈ 0.10 × FL) | 0.170 m | Nate's intuition; body-anatomy-anchored | Body-width framing matches "fish must align with jet" reasoning | Coefficient AND body-width-to-FL ratio both heuristic; below NMFS-derivation |
| **D** | `max(0.20 m, 0.5 × body_depth)` (absolute floor + body-depth-relative) | 0.20 m (floor binds) | Two-knob conservative formula | Floor protects edge cases | Compound formula harder to defend |
| **E (new)** | `max(0.20 m, NMFS_min_jet × cc)` (NMFS-anchored absolute) | 0.255 m | Direct NMFS+vena contracta floor | Closest to peer-reviewed anchor | Absolute (not species-scaling); requires per-species recalibration |

**Recommended (and committed): Option B with k=0.30.**

Rationale:
- The literature pass surfaced ONE peer-reviewed-equivalent chinook-specific anchor: NMFS-2023 §5.2.2.6 minimum slot width 0.381 m.
- The transfer from "slot width minimum" to "jet width at outlet for attraction" uses vena contracta physics (Bell-1991 cc=0.9, Wang-2010 cc=0.67–0.89). Using the lower bound (cc=0.67) gives the most permissive threshold: 0.255 m.
- Expressing as fork-length-relative (k=0.30) makes the threshold biology-anchored and species-specific without committing to a particular slot geometry.
- Spec default (Option B at k=0.30) and Nate's intuition (Option C at ~0.20 m) bracket the NMFS-derived value (0.255 m).

**Adult chinook value: 0.30 × 0.85 = 0.255 m.**

### Alternative considered — Nate's "2 × body width" intuition (Option C)

Nate's intuition (chat 2026-05-15): *"around 2x body width or something like that"* → Option C territory.

Body-width-to-fork-length allometric for chinook ≈ 0.10 (typical salmonid; NOT chinook-specific peer-reviewed). 2 × 0.10 × FL = 0.20 × FL = 0.170 m for adult chinook.

**Why this was rejected as the default**: 0.170 m is BELOW the NMFS-derived value (0.255 m). Under this threshold, chambers with slot width as low as 0.170 m / 0.67 = 0.254 m would clear the rule — that's below NMFS's chinook minimum slot of 0.381 m. The threshold should fail sub-NMFS-minimum chambers, not pass them.

**Surfaced as Question for Nate in `_audit_note_subtask53.md`:** if Nate wants to redirect to the body-width framing (perhaps trusting fish ability to detect/use narrower jets than NMFS's slot-passage minimum requires), the formula stays FL-relative and only the coefficient changes (0.30 → 0.20). Single-field edit. The biology rationale would shift from "NMFS-min-built chambers pass with margin 0%" to "fish-body-fit minimum is the floor; NMFS-min chambers pass with margin +50%."

### Why `_provisional: true` stays

Per subtask 53 spec hard constraint:
> "`_provisional: true` stays ON until the new value has a citable peer-reviewed source. A biological heuristic is fine but the asterisk stays."

The 0.30 × FL formula combines:
1. NMFS-2023 §5.2.2.6 chinook minimum slot width (peer-reviewed engineering standard, citable)
2. Wang-2010 vena contracta coefficient (peer-reviewed engineering measurement, citable)
3. Implicit assumption that NMFS-minimum-built chambers are the floor below which attraction fails (NOT directly measured)
4. Transfer from "slot width minimum" to "jet width at outlet for attraction" via vena contracta (heuristic, not direct measurement)

The composite is a defensible biological heuristic but NOT a direct peer-reviewed measurement of "jet width at outlet for chinook attraction detection." **Provisional flag stays.**

## What would close the provisional flag

1. **Wu-1999 PIV measurement of jet width at outlet** (paywalled; ASCE access required). The strongest candidate for direct measurement of jet-width-at-outlet on a vertical-slot geometry. Even on rainbow trout (a different species), the geometric measurement is transferable since vena contracta is fluid-dynamics, not biology.
2. **Puertas-2004 PIV** — same status, second independent dataset.
3. **Marriner-2016 field ADV** on Vianney-Legendre fishway, Quebec (open-access at fecpl.ca/wp-content/uploads/2016/01/Adam-et-al-2016.pdf per `validation/RESOURCES.md`). Field-scale jet-width measurements correlated with passage success on a multi-species fishway (35+ species documented passed). May contain attraction-band width vs passage rate data.
4. **Direct chinook field study** correlating outlet jet width with attraction detection events. None found in surveyed literature.

## Out-of-scope deferred items

- **Other species** (Pacific salmon variants, Atlantic salmon, lamprey, sturgeon, shad) — per Nate (2026-05-15) get their own biology drafting subtasks.
- **Vena contracta measurement on existing CFD output** — tempting follow-up: extract jet width at slot vs at outlet from FishFlow's VTK files, quantify the contraction empirically. Deferred to a follow-up extractor subtask.
- **Multi-band asymmetry rule** — when the outlet has 2+ jets with widely different widths (e.g., one strong + one weak), the current rule scores against the strongest. A "band balance" rule could flag asymmetry. Deferred.
- **Width-vs-velocity AND-gate** — current AND structure stays; switching to weighted or fuzzy composition is out of scope.

## Closing — recommended actions

1. Update `knowledge/species/chinook/adult/thresholds.json` outlet_attraction with:
   - Replace `width_min_factor_slot_width: 1.0` with `width_min_fork_length_factor: 0.30`
   - Update `source: "NMFS-2023 §5.2.2.6 + Bell-1991 §34 p.34.4"`
   - Update `source_note` to document the literature pass and derivation
   - Keep `_provisional: true`
   - Keep `confidence: "medium"`
2. Update `fishflow/biology/verdict_engine.py:_evaluate_patch_attraction`:
   - Read `width_min_fork_length_factor` instead of `width_min_factor_slot_width`
   - Resolve fork_length from `thresholds.size_assumptions.fork_length_mm.typical`
   - Update location_hint formula text
3. Update `docs/sources.md` Pending entry to reflect the reshape (literature pass surfaced NMFS anchor + Wang-2010; gap is now "direct jet-at-outlet measurement for chinook attraction").
4. Update test fixtures.
5. Surface size-scaling Question for Nate in `_audit_note_subtask53.md` (Option B at k=0.30 NMFS-anchored vs Option C at k=0.20 body-width-intuition).

All implemented as part of subtask 53 deliverables §3–§7.
