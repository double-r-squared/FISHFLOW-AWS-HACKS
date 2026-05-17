# Comprehensive chinook biology literature survey

**Date:** 2026-05-15
**Subtask:** 54 (`subtasks/54_chinook_biology_comprehensive_refresh.md`)
**Methodology pattern:** extends subtask 53's narrow-source pass (`docs/biology_research/attraction_band_width_2026-05-15.md`) across all 9 PDFs in `knowledge/species/general/`.
**Scope:** Adult and juvenile Chinook salmon (*Oncorhynchus tshawytscha*), all biology threshold dimensions (velocity, turbulence, shear, depth, drop, energy).

This document is the durable research artifact. Subtask bookkeeping at `_audit_note_subtask54.md`.

## Headline

- **USFWS-2024** (locally archived 2026-05-15) is **NEW** to the citation registry. Table 1 gives directly-citable chinook-specific values for swim performance + body-size requirements; mined comprehensively for the first time in subtask 54.
- **`min_swimming_depth` _provisional flag RESOLVED**: value revised 0.60 → 0.37 m, source = USFWS-2024 Table 1 (citing Matica 2020). The subtask 50 audit's longest-standing _provisional flag on a depth threshold is now anchored.
- **New `jump_height_max` _proposed entry**: 2.13 m for adult chinook (USFWS-2024 / Matica 2020). Not yet engine-consumed; flagged for biology specialist review per spec hard rule (b).
- **DISCREPANCY surfaced** between Bell-1991 (existing FishFlow source) and USFWS-2024/Matica-2020 (newer compilation) for `sustained_swim_max`: Bell 2.0 m/s vs Matica 3.12 m/s in the same biological category. No silent change made; surfaced to Nate per spec hard rule (b).
- **Liao-2007, Lacey-2012** confirmed to contain NO direct chinook-specific values relevant to current FishFlow thresholds. Both are framework / biomechanics papers cited elsewhere in the registry for the general principles they articulate.
- **Bell-1991** spot-checked beyond previously-mined chapters; no new chinook-specific values surfaced beyond Chapter 6 (Exhibit A swim speeds, already cited) and Chapter 34 (fishway entrance velocities, already cited).
- **NMFS-2023** spot-checked beyond §5.2.2.6 (already mined for subtask 53); §5.5 / §5.9 already cited; no new under-mined chinook content surfaced.

## Document-by-document survey

### 1. USFWS-2024 — *Passage Guidelines for Select Native Fishes of the Pacific Northwest*

`knowledge/species/general/fws-r1-fish-passage-guidelines-final-9-25-24_0.pdf` (2886 lines extracted).

**Citation**: US Fish and Wildlife Service. (2024). *Passage Guidelines for Select Native Fishes of the Pacific Northwest. Version 1.0, September 2024.* Vancouver, Washington: Pacific Region R1.

**Topical scope**: USFWS Region 1 regulatory guidance document for fish passage design in the Pacific Northwest. Primary focus: Bull Trout, Pacific Lamprey, White Sturgeon, and small-bodied native fishes. Chinook salmon appears as a comparison species in Table 1 (published swim speeds) and throughout the prose as a baseline against which other species' passage requirements are scaled.

**Chinook-relevant data extracted**:

**Table 1 (lines 412–530, extracted text)** — *Published swimming speeds of select PNW fish*. Adopts the Beamish (1978) swim-mode taxonomy (sustained / prolonged / burst).

For Chinook Salmon¹ (¹ attribution: Matica 2020):

| Parameter | Value | Unit |
|---|---|---|
| Cited Jumping | Y | — |
| Measured/Obs Jump Height | **2.13** | m |
| Minimum Flow Depth | **0.37** | m |
| Sustained (>200 min) | 1.04 | m/s |
| Prolonged (20 s to 200 min) | **3.12** | m/s |
| Burst (<20 s) | **6.83** | m/s |

**Verbatim Table 1 caption** (line 527–530): *"Table 1 Published swimming speeds of select PNW fish. From: Matica (2020) and Katopodis and Gervais (2016). Matica 2020¹, Mesa et al. 2008², Scheerer and Clements 2013³, Aedo et al. 2009⁴, Mesa and Weiland 2004⁵, Katapodis and Gervais 2016⁶. *When two speeds are listed, it indicates 'Juvenile / Adult'. Swimming speed definitions from Beamish (1978)."*

Chinook row has no asterisk → values are ADULT chinook (not juvenile / adult split).

**Beamish (1978) swim-mode definitions** (USFWS-2024 lines 328–343, paraphrasing Beamish):
- **Sustained**: extends for more than 200 minutes
- **Prolonged**: occurs for 20 seconds up to 200 minutes (includes "critical" as a subcategory — the maximum velocity fish can maintain for a specified time)
- **Burst**: up to 20 seconds
- **Cruising**: subcategory of sustained

**Cross-reference to current FishFlow thresholds** (semantic mappings between taxonomies):

| FishFlow rule | FishFlow definition | Beamish category | Bell-1991 category |
|---|---|---|---|
| `sustained_swim_max = 2.0 m/s` | ">30 s" (current description) | Prolonged | Sustained |
| `burst_swim_max = 6.7 m/s` | "<5 s" | Burst | Darting |
| `critical_swim_speed_ucrit = 3.5 m/s` | "~10 min fatigue" | Prolonged (specifically: critical sub-category) | Lower-darting boundary |

**Discrepancy analysis** for `sustained_swim_max`:
- Bell-1991 chinook sustained: 4–8 ft/s = 1.22–2.44 m/s (FishFlow uses 2.0 m/s at the upper end)
- USFWS-2024 / Matica-2020 chinook prolonged: 3.12 m/s

These cover the SAME biological category (minutes-long fishway-traversal swimming). The 56% delta is real and unresolved; both compilations are defensible. **Surfaced as Question for Nate** in `_audit_note_subtask54.md` per spec hard rule (b).

**Other USFWS-2024 content**:

- Line 1278–1279 prose: *"For comparison, the mean critical swimming speed of Chinook Salmon is ~5 m/s (Bell 1991; Table 1)."* — This is INTERNALLY INCONSISTENT with USFWS-2024's own Table 1, which shows chinook prolonged 3.12 m/s and burst 6.83 m/s (neither is ~5 m/s). The "~5 m/s" prose appears to be a rough mid-range gloss between prolonged and burst; not a fourth tabulated value. Documenting as data-quality flag, not as an additional value source.

- Section "Bull Trout Surrogates" (lines 921–935) notes: *"juvenile and fry Chinook salmon can reasonably be used as a surrogate for juvenile and fry Bull Trout because they: (1) use the same habitat types, (2) are of similar size, and (3) have comparable swimming abilities (Barrows et al. 2016)."* — supports the converse: juvenile Bull Trout values can inform future juvenile-chinook research where Matica 2020 doesn't have direct juvenile data.

- Beyond Table 1, USFWS-2024 doesn't quantify chinook-specific attraction width, vorticity tolerance, TKE tolerance, or shear thresholds. The document is focused on Bull Trout / Pacific Lamprey / White Sturgeon / small-bodied native fishes; chinook is treated as a comparison baseline rather than the primary subject.

**Matica 2020 attribution** (line 2570–2572): *"Matica Z. 2020. Considerations for Multi-Species Fish Passage in California: A Literature Review. San Francisco Estuary and Watershed Science, 18(3)."* — peer-reviewed open-access. Not locally archived. The chinook values in USFWS-2024 Table 1 are compiled from Matica's literature review of California / Pacific salmonid passage literature; primary measurement sources are within Matica 2020.

### 2. NMFS-2023 — *Anadromous Salmonid Passage Design Manual*

`knowledge/species/general/anadromous-salmonid-passage-design.pdf` (verified identical to existing `docs/sources/nmfs-2023-anadromous-salmonid-passage-design-manual.txt` via head comparison — first 8 lines match exactly).

Already cited extensively across subtasks 16, 18, 19a, 23, 50, 53. Spot-check at subtask 54 surfaces NO new chinook-specific content beyond previously-mined sections:
- §5.2.2.4 (attraction flow proportions)
- §5.2.2.5 (hydraulic drop) — cited
- §5.2.2.6 (entrance dimensions) — cited (subtask 53 chinook minimum slot width 1.25 ft anchor)
- §5.5.2.1.1 (slot widths)
- §5.5.3.1 (hydraulic drop between pools) — cited (`max_drop_per_pool`)
- §5.5.3.3 (pool dimensions) — cited (`pocket_count_minimum` lasso filters + `min_pool_depth`)
- §5.9.2.3.3 (resting-pool average velocity) — cited (1 ft/s = `pocket_velocity_max_mps`)

No additional chinook-specific values worth adding to thresholds.json.

### 3. Bell-1991 — *Fisheries Handbook of Engineering Requirements and Biological Criteria*

`knowledge/species/general/Bell_1991_*.pdf` (34019 lines extracted via pdftotext; OCR-quality varies — Exhibit A chart on p.6.3 didn't extract cleanly as a table, but the surrounding text confirms the chinook sustained 4–8 ft/s and darting 8–22 ft/s ranges previously verified).

Already cited across subtasks 16, 22, 23, 50, 52, 53. Spot-check at subtask 54 surfaced one additional reference worth noting:

**Bell-1991 §31 p.31.1 line 28825** (verbatim — used in subtask 53):
> *"If the entrance of a culvert is not flaired, a coefficient of contraction of 0.9 should be applied in determining the entrance velocities."*

Bell-1991 cc=0.9 is a conservative engineering vena contracta value, parallel to Wang-2010's measured cc=0.67–0.89 range. Used in subtask 53 for the outlet_attraction width threshold derivation; no new thresholds in subtask 54.

No new chinook-specific values surfaced beyond the previously-mined Chapter 6 (Exhibit A swim speeds), Chapter 34 (fishway entrance velocities), and Chapter 31 (culvert vena contracta).

### 4. Webb-Cotel-2010 — *Turbulence: does vorticity affect the structure and shape of body and fin propulsors?*

`knowledge/species/general/Turbulence- Does Vorticity Affect...Anna's Archive.pdf` (locally archived 2026-05-14 ahead of subtask 52).

Already cited fully in subtask 52 for the vorticity threshold anchor (10 s⁻¹ stability-loss reference at R = 0.25L–0.5L destabilizing eddy condition). No new chinook-specific values for subtask 54.

### 5. Tritico-Cotel-2010 — *Effects of turbulent eddies on stability and critical swimming speed of creek chub*

`knowledge/species/general/2284.pdf` (Tritico-Cotel-2010; the "2284" filename was the previous identification mystery — confirmed as Tritico-Cotel-2010 via DOI 10.1242/jeb.041806 = J. Exp. Biol. 213: 2284–2293).

Already cited fully in subtask 22, 24, 50, 52 for vorticity / eddy-size physics. Creek chub primary measurement, transferred-by-analogy to chinook. No new chinook-specific values for subtask 54.

### 6. Lacey-2012 — IPOS framework paper

`knowledge/species/general/2011Lacey_etal..pdf` (no chinook mentions; framework paper introducing the IPOS taxonomy — Intensity, Periodicity, Orientation, Scale — for turbulence-on-fish parameters).

Already cited in subtasks 20, 50, 52. Subtask 54 grep for `chinook|Oncorhynchus tsh|sockeye.*adult|adult.*sockeye` returns zero matches. **NO chinook-relevant content.** The paper supports the cross-species turbulence framework (used by Webb-Cotel-2010 + Tritico-Cotel-2010 as a context paper) but doesn't quantify chinook-specific tolerance values.

### 7. Liao-2007 — *A review of fish swimming mechanics and behaviour in altered flows*

`knowledge/species/general/rstb20072082.pdf` (Phil. Trans. R. Soc. B 362: 1973–1993, doi:10.1098/rstb.2007.2082; first comprehensively mined in subtask 54).

**Citation**: Liao, J.C. (2007). *A review of fish swimming mechanics and behaviour in altered flows.* Philosophical Transactions of the Royal Society B, 362, 1973–1993.

**Topical scope**: peer-reviewed review of fish biomechanics in altered flows (vortex-shedding wakes, bow wakes, Kármán streets, lateral-line + vision in flow detection). Primary experimental focus on **rainbow trout** (Oncorhynchus mykiss); chinook salmon appears only in a reference list citation (line 1963: "juvenile chinook salmon and steelhead trout in two Idaho streams"). The review's findings apply to salmonids generally; rainbow trout serves as the canonical experimental subject.

**Chinook-relevant data extracted**: none directly. The salmonid-general findings worth flagging for FishFlow context (already partially used in `knowledge/species/general/physiology_principles.md` + `turbulence_research_notes.md`):

- **Lateral line + vision both contribute to flow detection** (lines 30, 1402–1510). Blocking the lateral line interferes with the fish's ability to hold station in altered flows. Relevant context for the deferred-biology `_future_biology_extension` factors in `attraction_flow_min` (subtask 19a; lateral-line detection range, search-behavior radius, velocity-gradient sensitivity).
- **Kármán gait**: rainbow trout synchronize body motions to vortex shedding frequency behind D-section cylinders. Confirmed body-length-relative R range (R = 0.15L–0.25L for positive impact). Consistent with Webb-Cotel-2010's positive-impact eddy-size range (already cited in subtask 52).
- **Reynolds number range for Kármán gait**: 300 < Re < 150,000 (line 796–797). Adult chinook in fishway slot velocities operates at Re ~10⁵; juvenile chinook ~10⁴ — both within the Kármán-gait Re range.

**No new chinook-specific thresholds.** Liao-2007 strengthens the general framework underpinning Webb-Cotel-2010's vorticity citation but doesn't add a new threshold-anchoring data point.

### 8. Brett-1964 — *Respiratory metabolism and swimming performance of young sockeye salmon*

`knowledge/species/general/The Respiratory Metabolism...Brett, J_ R_...Anna's Archive.pdf`. Already cited in subtask 22 for the U_crit concept origination (Brett-1964 p.1201 explicitly defines critical swimming speed via fatigue-curve threshold; yearling sockeye, not chinook). No new chinook-specific values surfaced; sockeye-to-chinook extrapolation already documented in subtask 22 / 23.

### 9. Brett-1965 — *The swimming energetics of salmon*

`knowledge/species/general/The Swimming Energetics of Salmon...Brett, J_ R_...Anna's Archive.pdf`. Already cited in subtask 22 for body-size sustained-speed scaling (8-inch sockeye 4.1 BL/s, 24-inch 2.5 BL/s; extrapolated to adult chinook ~2.0 BL/s = 1.7 m/s). No new chinook-specific values surfaced in subtask 54.

### 10. Castro-Santos-2005 — *Optimal swim speeds for traversing velocity barriers*

`knowledge/species/general/TedCastroSantosJEB2005.pdf`. Already cited in subtask 22 for the distance-maximizing framework (non-salmonid species: American shad, alewife, blueback herring, striped bass, walleye, white sucker). Subtask 22 verified the paper does NOT supply chinook-specific values. No new content for subtask 54.

## Synthesis

### Thresholds tightened (with old → new + source)

| Rule | Before | After | Source |
|---|---|---|---|
| `depth_thresholds_m.min_swimming_depth` | 0.60 m, engineering-convention, confidence: low-medium, `_provisional: true` | **0.37 m**, USFWS-2024 Table 1 (citing Matica 2020), confidence: medium, `_provisional` REMOVED | USFWS-2024 / Matica-2020 |

### Thresholds confirmed (no change but new corroborating source)

| Rule | Value (unchanged) | Original source | New corroborating source |
|---|---|---|---|
| `velocity_thresholds_mps.burst_swim_max` | 6.7 m/s | Bell-1991 §6 Exhibit A p.6.3 | USFWS-2024 Table 1 (6.83 m/s; within 1.9%) — added to source_note as corroborator |
| `velocity_thresholds_mps.critical_swim_speed_ucrit` | 3.5 m/s | Bell-1991 §6 Exhibit A p.6.3 | USFWS-2024 Table 1 (3.12 m/s; within 11%, USFWS lower) — added to source_note as near-agreement; potential future tightening |

### New thresholds added (NEW _proposed: true entries)

| Rule | Value | Source | Status |
|---|---|---|---|
| `depth_thresholds_m.jump_height_max` | 2.13 m | USFWS-2024 Table 1 (citing Matica 2020) | `_proposed: true`; not yet engine-consumed; flagged for biology specialist + non-vertical-slot template integration |

### `_provisional` flags resolved

| Rule | Resolution |
|---|---|
| `depth_thresholds_m.min_swimming_depth` | RESOLVED — USFWS-2024 Table 1 (citing Matica 2020) provides directly-citable chinook value 0.37 m. Subtask 50's `_provisional: true` flag retired. |

### `_provisional` flags retained (no resolution in subtask 54)

| Rule | Why still provisional |
|---|---|
| `velocity_thresholds_mps.outlet_attraction` (width_min_fork_length_factor) | No direct PIV measurement of jet-width-at-outlet for chinook attraction in surveyed literature (subtask 53 + 54 confirmed gap) |
| `velocity_thresholds_mps.pocket_count_minimum` (area_ratio cutoff) | No peer-reviewed adult-salmonid minimum spatial-velocity-gradient anchor (subtask 51 + 54 confirmed gap) |
| `turbulence_thresholds.tke_tolerable_max` | Smith-2005 / Smith-2006 / Coombs / Bleckmann lateral-line literature not locally archived (subtask 50 + 54 confirmed gap) |
| `energy_budget.fishway_traversal_burst_count_max` | No peer-reviewed cumulative-burst-event rule; Hammer-1995 not locally archived (subtask 50 + 54 confirmed gap) |

### Discrepancy surfaced (NOT silently resolved)

`velocity_thresholds_mps.sustained_swim_max`: Bell-1991 chinook sustained (Bell taxonomy: minutes-long swimming) = 4–8 ft/s = 1.22–2.44 m/s → FishFlow's existing 2.0 m/s anchor. USFWS-2024 / Matica-2020 chinook prolonged (Beamish taxonomy: 20 s to 200 min) = 3.12 m/s. SAME biological category, 56% delta. **No silent change made**. Surfaced to Nate in `_audit_note_subtask54.md` per spec hard rule (b).

### Biology data captured that doesn't yet have rule infrastructure

Input for subtask 55 (generalist):

| Datum | Source | What rule(s) it could anchor |
|---|---|---|
| Chinook adult jump height = 2.13 m | USFWS-2024 / Matica-2020 | A jump-height rule for pool-and-weir / culvert templates (vertical-slot doesn't need); added as `_proposed: true` in adult thresholds.json. Integration requires new `jump_height` rule_kind dispatcher reading geometry-side max-vertical-drop from STL or template — out of subtask 54 scope per spec hard rule (b). |
| Chinook adult prolonged swim 3.12 m/s | USFWS-2024 / Matica-2020 | Re-anchor `sustained_swim_max` if Nate redirects per discrepancy resolution |
| Chinook adult sustained (>200 min) 1.04 m/s | USFWS-2024 / Matica-2020 | Could anchor a NEW long-duration-sustained threshold (multi-pool ladder energy budget); doesn't currently exist as a rule |
| Beamish (1978) swim-mode taxonomy | USFWS-2024 lines 328–343 | Documentation / vocabulary clarification across thresholds.json; FishFlow's existing rule names mix Bell terminology (sustained/darting) with Beamish-compatible semantics (sustained=prolonged in Beamish) — a future renaming exercise could align |
| Lateral-line + vision flow-detection role | Liao-2007 | Already supports the deferred `_future_biology_extension` factors in `attraction_flow_min` (subtask 19a); explicit lateral-line / search-behavior thresholds remain pending biologist literature acquisition |

### Updates to other species' thresholds

**Juvenile chinook** — per Nate 2026-05-15 lock-in, NO updates this subtask. USFWS-2024 Table 1 doesn't split juvenile/adult for Chinook (single row, no asterisk). Juvenile-specific thresholds (Bell-1991 Exhibit B + engineering-convention) stay as-is. Future juvenile biology subtask could re-survey juvenile-specific sources.

**Other species (steelhead, coho, sockeye, pink, chum, Atlantic salmon, lamprey, sturgeon, shad)** — out of scope per chinook-only lock-in. USFWS-2024 Table 1 has Bull Trout / White Sturgeon / Pacific Lamprey / etc. rows that could anchor those species' thresholds when they get their own biology subtasks.

## Acquisition targets

For future biology specialist subtasks to close remaining provisional gaps:

1. **Matica 2020 PDF** — *Considerations for Multi-Species Fish Passage in California: A Literature Review*. San Francisco Estuary and Watershed Science 18(3). OPEN ACCESS at sfestuary.org. The underlying citation behind USFWS-2024 Table 1's chinook values; verifying Matica's primary-source attributions would strengthen the chain. Should be acquired.
2. **WDFW Stream Crossing Design Guidelines 2013** — referenced in the original `min_swimming_depth` engineering-convention source_note. Now superseded by USFWS-2024 for chinook depth; WDFW-2013 may have other useful chinook-relevant values not yet mined.
3. **Smith-2005 + Smith-2006 (Trans. Amer. Fish. Soc.)** — cited by Lacey-2012 for juvenile rainbow trout TKE behavioral response. Would close `tke_tolerable_max` provisional.
4. **Hammer-1995** (Comparative Biochemistry and Physiology Part A 112(1)) — salmonid fatigue / recovery data. Would inform `fishway_traversal_burst_count_max` cumulative-event derivation.
5. **Wu-1999 / Puertas-2004 PIV** (ASCE paywalled). Would close `outlet_attraction.width_min_fork_length_factor` provisional with direct PIV measurement of jet-width-at-outlet.
6. **Tritico (2009) PhD thesis** (UMich repository; attempted in subtask 52, returned HTTP 403). Underlying experimental source for Webb-Cotel-2010's 10 s⁻¹ vorticity reference.
7. **Coombs & Montgomery 1999 + Bleckmann & Zelick 2009** — salmonid lateral-line mechanosensation papers cited by Liao-2007 / Lacey-2012. Could close pocket area-ratio cutoff provisional + inform `attraction_flow_min` lateral-line factors.

## Conclusion

Subtask 54's comprehensive sweep of `knowledge/species/general/` PDFs surfaced **one major source addition (USFWS-2024)** with chinook-specific tabulated values. The biggest concrete impact: `min_swimming_depth` _provisional flag resolved (0.60 → 0.37 m). A new `_proposed` rule (`jump_height_max = 2.13 m`) is surfaced for biology specialist review. Five other locally-archived sources (Liao-2007, Lacey-2012, Brett-1964, Brett-1965, Castro-Santos-2005, Tritico-Cotel-2010, Webb-Cotel-2010, Bell-1991, NMFS-2023) confirmed to contain no new chinook-specific threshold-anchoring values beyond what previous subtasks already extracted. Four `_provisional` flags retained (outlet_attraction width factor, pocket area-ratio cutoff, TKE tolerance, burst-event budget) — the underlying gaps require source acquisition outside the locally-archived pool.

Most consequential **open question for Nate**: the 56% delta between Bell-1991 and USFWS-2024 chinook sustained-swim values is a real conflict between two compilations. The choice between defending Bell's conservative value or updating to USFWS's current-standard value affects whether design verdicts on borderline chambers pass or fail. Documented in `_audit_note_subtask54.md` for biology-specialist decision.
