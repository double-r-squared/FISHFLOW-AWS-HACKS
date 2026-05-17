# FishFlow knowledge sources

Master bibliography for every external source cited by `knowledge/`. Each source has a short ID (e.g. `NMFS-2022`); knowledge JSON files reference that ID via `"source": "NMFS-2022"` fields. When a source updates (new revision of an agency document, new peer-reviewed paper supersedes an older one), look up which JSON files cite it via `grep -r "NMFS-2022" knowledge/`.

Two sections below: **Active** sources cited by current `knowledge/` content; **Pending** sources we'll need when scope expands but aren't using yet. When expanding scope, move entries from Pending to Active.

---

## Active sources (currently cited)

### NMFS-2023
**National Marine Fisheries Service. (2022, addendum #1 February 22, 2023). NOAA Fisheries West Coast Region Anadromous Salmonid Passage Design Manual.** NOAA Fisheries West Coast Region, Portland, Oregon.
- URL: https://media.fisheries.noaa.gov/2023-02/anadromous-salmonid-passage-design.pdf
- Landing page: https://www.fisheries.noaa.gov/resource/document/anadromous-salmonid-passage-facility-design-manual
- Local copy: `docs/sources/nmfs-2023-anadromous-salmonid-passage-design-manual.pdf` (and `.txt` extracted via pdftotext for grep-based reanalysis)
- Revision used: original issue June 2022, Addendum #1 issued February 22, 2023 (only change in Addendum #1 was removal of year(s) from title page and Figure 1)
- Supersedes: Northwest Region's *Anadromous Salmonid Passage Facility Design* (July 2011) and Southwest Region's *Fish Screening Criteria for Anadromous Salmonids* (January 1997)
- Status: agency design standard (the canonical reference for Pacific salmonid fish passage in the US WCR — WA, OR, ID, CA)
- Confidence: high — what working hydraulic engineers cite
- Used by:
  - `knowledge/species/chinook/juvenile/thresholds.json` — slot velocity (NMFS §5.10.3.3 derived with conservative margin), swim depth (engineering-convention; WDFW-2013 as typical formal source)
  - `knowledge/species/chinook/adult/thresholds.json` — verified: slot velocity (§5.5.3.1 derived), pool depth (§5.5.3.3), drop height (§5.5.3.1); pool average velocity (`design_max_in_pool`, subtask 18, 2026-05-06) anchored to §5.9.2.3.3 resting-pool average velocity ≤ 1 ft/s = 0.30 m/s, transferred by analogy from Denil/ASP intermediate-resting-pool context to vertical-slot pools (NMFS-2023 doesn't directly codify a vertical-slot pool velocity criterion — it uses the volumetric §5.5.3.5 EDF criterion); pocket-size analog for `design_max_in_pool` feature_predicate (subtask 19a, 2026-05-06): NMFS-2023 §5.5.3.3 p.69 specifies minimum vertical-slot pool dimensions of 8 ft long × 6 ft wide × 5 ft deep (= 2.44 × 1.83 × 1.52 m); the 1.83 m pool-width minimum is ≈ 2.15 × adult chinook fork_length (850 mm), supporting N=2 as the "comfortable rest with turning room" multiplier in the `min_diameter_multiplier_fork_length` filter param; engineering-convention (pending biologist review): swim depth
- Verification status (2026-05-06): subtask-16 + subtask-18 + subtask-19a cleanup. Adult attraction velocity moved to Bell-1991 (subtask 16); adult pool average velocity moved to NMFS-2023 §5.9.2.3.3 (subtask 18); both rules gained feature_predicate schema citing NMFS-2023 §5.5.3.3 for the pocket-size analog (subtask 19a). Remaining engineering-convention adult threshold: `min_swimming_depth`. The jet area_factor (0.5 × slot cross-section) in `attraction_flow_min`'s feature_predicate is also engineering-convention — documented inline in the rule's `source_note` and `_filter_params_note`, with deferred biology factors cataloged in `_future_biology_extension` for a future biology-specialist subtask (see Pending sources below).

### Castro-Santos-2005
**Castro-Santos, T. (2005). Optimal swim speeds for traversing velocity barriers: An analysis of volitional high-speed swimming behavior of migratory fishes.** Journal of Experimental Biology, 208(3), 421–432. https://doi.org/10.1242/jeb.01380
- Local copy: `knowledge/species/general/TedCastroSantosJEB2005.pdf` (uploaded 2026-05-07; full paper read in subtask 22)
- Status: peer-reviewed primary research on six non-salmonid species (American shad, alewife, blueback herring, striped bass, walleye, white sucker; FL 217–580 mm). The paper's contribution is the distance-maximizing analytical framework (lnT = a + bU_s; U_opt; U_fcrit) for single-attempt passage at velocity barriers — NOT chinook-specific velocity values.
- Confidence: high (for the framework + the empirical coefficients on the studied non-salmonid species).
- Used by:
  - **No FishFlow threshold currently cites this paper directly** post-subtask-23 (2026-05-07). Castro-Santos-2005 was previously over-attributed to `burst_swim_max`, `critical_swim_speed_ucrit`, and `fishway_traversal_burst_count_max` for adult chinook; full-source verification (subtask 22) confirmed these values are NOT in this paper. The reattributions landed in subtask 23: burst_swim_max + critical_swim_speed_ucrit → Bell-1991 §6 Exhibit A p.6.3; fishway_traversal_burst_count_max → engineering-convention.
  - **Castro-Santos-2005 stays valid as a framework citation** for any future biology subtask that uses U_opt / U_fcrit / lnT-as-bU_s machinery to derive chinook-specific anaerobic-capacity values from BL/s + fatigue-time data. The framework is biology-defensible and applicable; only the specific-chinook-value attribution was incorrect.

### Lacey-2012
**Lacey, R.W.J., Neary, V.S., Liao, J.C., Enders, E.C., & Tritico, H.M. (2012). The IPOS framework: Linking fish swimming performance in altered flows from laboratory experiments to rivers.** River Research and Applications, 28(4), 429–443. https://doi.org/10.1002/rra.1584
- Local copy: `knowledge/species/general/2011Lacey_etal..pdf` (open-access mirror from Liao Lab; obtained 2026-05-06 during subtask 20 source review)
- Status: peer-reviewed framework / synthesis paper (NOT an experimental measurement paper — the contribution is the IPOS taxonomy: Intensity, Periodicity, Orientation, Scale)
- Confidence: medium-high *as a framework reference for organising turbulence-on-fish parameters*. Specific quantitative thresholds attributed to this paper warrant LOWER confidence — the paper synthesises the field rather than supplying canonical numerical anchors.
- Used by:
  - **Subtask 23 (2026-05-07) reclassified** the TKE and vorticity attributions away from Lacey-2012 — both adult (`tke_tolerable_max = 0.20 m²/s²`) and juvenile (`tke_disorienting_max = 0.05 m²/s²`) TKE thresholds, plus juvenile `vorticity_threshold_per_s = 5.0 s⁻¹`, are all now `source: engineering-convention` with substantive source_notes citing Lacey-2012 as a framework reference but acknowledging the values are FishFlow-author syntheses. This parallels subtask 20's adult vorticity reclassification (2026-05-06).
  - **Subtask 23 (2026-05-07) reattributed** the adult and juvenile `eddy_size_problematic_m` thresholds away from Lacey-2012 to **Tritico-Cotel-2010** (the actual primary experimental source for the 76%-of-body-length spill threshold; Lacey-2012 cites Tritico-Cotel-2010 for this finding).
  - **Lacey-2012 currently cited by NO FishFlow threshold post-subtask-23.** The paper retains its Active source entry as the canonical IPOS-framework reference for any future biology-specialist subtask that uses the framework's *taxonomy* (Intensity, Periodicity, Orientation, Scale) rather than specific numerical values.

### Bell-1991
**Bell, M.C. (prepared); U.S. Army Corps of Engineers, North Pacific Division. (1991, 3rd edition; 1st edition 1973). Fisheries Handbook of Engineering Requirements and Biological Criteria.** Fish Passage Development and Evaluation Program. Portland, Oregon. 307 pages.
- Local copy: `knowledge/species/general/Bell_1991_Fisheries_handbook_of_engineering_requirements_and.pdf` (uploaded 2026-05-07; verified by subtasks 22 + 23)
- Status: USACE engineering handbook; the canonical reference for fish-passage facility design. The 3rd edition (1991) is the standard cited form; this is the "Bell-1991" of the field.
- Confidence: high for engineering-design criteria (sourced from 62 references including Pacific-salmon field studies + Brett's lab work); medium-high for specific velocity values (compilation rather than primary measurement).
- Used by:
  - `knowledge/species/chinook/adult/thresholds.json` — **adult velocity values cite Chapter 6 Exhibit A page 6.3**: `burst_swim_max = 6.7 m/s` (top of darting range 8–22 ft/s; reattributed from Castro-Santos-2005 in subtask 23); `sustained_swim_max = 2.0 m/s` (within sustained range 4–8 ft/s); `critical_swim_speed_ucrit = 3.5 m/s` (lower-darting / U_crit conventional; reattributed from Castro-Santos-2005 in subtask 23). Also: `attraction_flow_min = 2.0 m/s` (subtask 16) anchors to Bell-1991 sustained_swim_max **plus** Bell-1991 §34 page 34.4 entrance-velocities recommendation (4–8 fps = 1.2–2.4 m/s); subtask 23 added the §34 page reference. Also: `design_max_in_pool = 0.30 m/s` (subtask 18; NMFS-2023 §5.9.2.3.3 attribution) traces deeper to Bell-1991 Chapter 34 page 34.4 "Resting areas. Assumed to be velocities of 1 fps or less in pools, or 0.1 of normal swimming speed." Bell-1991 (1973 first edition) predates NMFS-2023 (2022); NMFS-2023 inherited this value.
  - `knowledge/species/chinook/juvenile/thresholds.json` — juvenile velocity values cite **Chapter 6 Exhibit B page 6.4** (juvenile sockeye / coho data; juvenile chinook not directly charted, values are FishFlow-author extrapolations from juvenile sockeye 5"/coho data): `sustained_swim_max = 0.46 m/s`, `burst_swim_max = 2.13 m/s`. Subtask 23 added the §6 Exhibit B page reference.

### Brett-1964
**Brett, J.R. (1964). The respiratory metabolism and swimming performance of young sockeye salmon.** *Journal of the Fisheries Research Board of Canada* 21(5): 1183–1226. DOI: 10.1139/f64-103.
- Local copy: `knowledge/species/general/The Respiratory Metabolism and Swimming Performance of Young -- Brett, J_ R_ ...pdf` (uploaded 2026-05-07; verified by subtask 22)
- Status: peer-reviewed primary research. **Original source of the "critical swimming speed" (U_crit) concept** (page 1201).
- Confidence: high for sockeye yearling physiology; chinook-adult extrapolation requires species + life-stage transfer through Bell-1991's compilation.
- Used by:
  - Indirectly via Bell-1991's compilation. Brett-1964 is reference 38 of 62 in Bell-1991 Chapter 6's reference list. The U_crit concept (critical_swim_speed_ucrit) and the sustained-vs-prolonged transition (the "200–300 min break" in the fatigue curve) both originate here. Recovery time ~190 min per Brett-1964 Table III aligns with Bell-1991's "up to 2 hours" recovery statement.

### Tritico-Cotel-2010
**Tritico, H.M., & Cotel, A.J. (2010). The effects of turbulent eddies on the stability and critical swimming speed of creek chub (Semotilus atromaculatus).** *Journal of Experimental Biology* 213: 2284–2293. DOI: 10.1242/jeb.041806.
- Local copy: `knowledge/species/general/2284.pdf` (uploaded 2026-05-06; full paper read in subtask 22)
- Status: peer-reviewed primary research on creek chub (*Semotilus atromaculatus*; non-salmonid cyprinid, FL 12.2 ± 0.9 cm, mass 16.8 ± 3.5 g) at flume velocities 8.5–50.2 cm/s. Quantitative spill-onset threshold: 95th-percentile eddy diameter ≥ 76% × fish body length triggers stability spills. Spill-onset vorticity ~7.4 s⁻¹ at 27.7 cm/s flow. Eddy-orientation factor ~2.5× (large-horizontal cylinders → 77 spills; large-vertical → 31 spills).
- Confidence: high for the body-length-relative spill threshold (76% × FL) — the cleanest empirical anchor for eddy-size-vs-fish-length physics in the available literature. Lower confidence for cross-species transfer to chinook (Re-regime + body-shape differences); see `knowledge/species/general/physiology_principles.md` §3 for the full Reynolds-similarity discussion.
- Used by:
  - `knowledge/species/chinook/adult/thresholds.json` — `eddy_size_problematic_m` adult range 0.50–0.85 m (subtask 23, 2026-05-07; reattributed from Lacey-2012). Centered on 76% × FL anchor for adult chinook (FL 0.85 m → 0.65 m anchor); range brackets the threshold as a representative onset rather than a sharp boundary.
  - `knowledge/species/chinook/juvenile/thresholds.json` — `eddy_size_problematic_m` juvenile range 0.045–0.075 m (subtask 23, 2026-05-07; reattributed from Lacey-2012). Centered on 76% × FL_typical = 0.057 m for juvenile chinook FL 75 mm. Re-regime match is closer for juvenile chinook than for adult (Tritico-Cotel-2010 lab Re ~6×10⁴; juvenile chinook in fishways ~7.5×10⁴), strengthening the transfer-by-analogy.
  - **Engine consumption (subtask 24, 2026-05-07)**: the eddy-size rule is now engine-consumed via subtask 19b's `feature_predicate` framework. Q-criterion (Hunt-Wray-Moin 1988; rotation-dominated cells where Q > 0) seeds connected-components detection in `fishflow/metrics/extractor.py`; bounding-circle diameter classifies each component against the static [min, max] band in thresholds.json (adult 0.50–0.85 m, juvenile 0.045–0.075 m). The rule fails on `count_valid > 0` (any single problematic-sized eddy fails). The static range was retained over a runtime-derived threshold so the band brackets the 76% × FL anchor as a representative onset rather than a sharp boundary — matching Tritico-Cotel-2010's experimental finding that the spill threshold is a probabilistic distribution centered on 76%, not a step function.

### Brett-1965
**Brett, J.R. (1965). The swimming energetics of salmon.** *Scientific American* 213(2): 80–85. DOI: 10.1038/scientificamerican0865-80.
- Local copy: `knowledge/species/general/The Swimming Energetics of Salmon -- Brett, J_ R_ ...pdf` (uploaded 2026-05-07; verified by subtask 22)
- Status: peer-reviewed popular-audience overview of Brett's primary research. Contains body-size-relative sustained-speed data: 8-inch sockeye = 4.1 BL/s; 24-inch sockeye = 2.5 BL/s.
- Confidence: medium for sustained-speed body-length scaling (popular-article presentation; full primary data in Brett's other papers including Brett-1964 and Brett-1967).
- Used by:
  - Indirectly via Bell-1991's compilation. Brett-1965 is the popular-audience body-size-scaling reference; FishFlow's adult chinook (33-inch / FL=0.85m) sustained-velocity extrapolation from Brett-1965's 2.5 BL/s for 24-inch sockeye gives ~2.0 BL/s × 0.85 m = 1.7 m/s, close to Bell-1991's 2.0 m/s value (which has chinook's larger size + stronger swimming providing the upward refinement).

### Neitzel-2004
**Neitzel, D.A., Dauble, D.D., Čada, G.F., Richmond, M.C., Guensch, G.R., Mueller, R.P., Abernethy, C.S., & Amidan, B. (2004). Survival Estimates for Juvenile Fish Subjected to a Laboratory-Generated Shear Environment.** Transactions of the American Fisheries Society, 133(2), 447–454. (Battelle / Pacific Northwest National Laboratory work)
- Status: peer-reviewed laboratory study
- Confidence: medium-high for shear thresholds
- Used by:
  - `knowledge/species/chinook/juvenile/thresholds.json` — shear strain rate injury threshold
  - `knowledge/species/chinook/adult/thresholds.json` — shear strain rate (less limiting for adults)

### Matica-2020
**Matica, Z. (2020). Considerations for Multi-Species Fish Passage in California: A Literature Review.** *San Francisco Estuary and Watershed Science* 18(3), Article 6. DOI: 10.15447/sfews.2020v18iss3art6.
- Local copy: `knowledge/species/general/matica_2020_multi_species_fish_passage.pdf` (uploaded 2026-05-15; was previously cited via USFWS-2024's references — direct PDF acquisition closes the citation chain).
- Status: peer-reviewed literature review in *San Francisco Estuary and Watershed Science*. CALIFORNIA-focused — Central Valley species + anadromous salmonids + lamprey + sturgeon. Underlies USFWS-2024 Table 1's chinook + lamprey + sturgeon + riffle-sculpin values; USFWS adopted Matica's compilation directly.
- Verified content (subtask multi-species follow-up, 2026-05-15):
  - **Table 1 (page 9-10 of PDF)** — tabulated swim-performance + fish-passage values for 16 California species. Columns: Migration time | Life stage + direction | Migration frequency by Water Year | Min depth of flow | Jump (Y/N) | Max jump height | Jump height (m) | Cruising speed (m/s) | Sustained speed (m/s; max sustained) | Burst speed (m/s) | Non-leaping passage.
  - **Beamish (1978) taxonomy adopted**: Cruising = Beamish "sustained" (>200 min); Sustained = Beamish "prolonged" (>20 s); Burst = Beamish "burst" (<20 s). FishFlow naming uses Bell taxonomy; semantic mappings handled in source_notes.
  - Direct chinook adult values (sustained 3.12, burst 6.83, depth 0.37, jump 2.13) — match USFWS-2024 Table 1 byte-for-byte (USFWS-2024 cites Matica directly).
  - Direct **steelhead adult** values: depth 0.37 m; jump 2.44-3.66 m (Bjornn and Reiser 1991); cruising 1.04; **sustained 4.18; burst 8.08 m/s**. STRONGEST PNW salmonid in Matica's table — steelhead's migratory swim adaptation evident.
  - Direct **chinook juvenile** values: depth 0.30 m; jump 0.30 m for 80-100mm fry; cruising 0-0.46; sustained 0.76; burst 1.52 m/s.
  - Direct values for: Pacific Lamprey, White Sturgeon, Riffle Sculpin, Sacramento Pikeminnow, Hardhead, Hitch, Sacramento Splittail, Sacramento Sucker, Sacramento Blackfish, California Roach, Tule Perch.
  - **Does NOT cover**: coho, sockeye, pink, chum (PNW-only species without significant Central Valley populations). These 4 Pacific salmonid species remain placeholder-state pending Bell-1991 Exhibit A clean acquisition or other source.
- Used by:
  - `knowledge/species/steelhead/adult/thresholds.json` — `sustained_swim_max = 4.18 m/s`, `burst_swim_max = 8.08 m/s`, `min_swimming_depth = 0.37 m`, `jump_height_max = 3.05 m` (subtask multi-species follow-up, 2026-05-15; Matica 2020 sourced — replaces body-length-scaled placeholders).
  - Confirms / re-anchors USFWS-2024-mediated citations on: `chinook adult` (subtask 54), `pacific_lamprey adult` (multi-species scaffold), `white_sturgeon adult` (multi-species scaffold), `riffle_sculpin adult` (multi-species scaffold). Source attribution chain: USFWS-2024 Table 1 → Matica 2020 → underlying primary studies (Bell 1990, Bjornn and Reiser 1991, NMFS 2008, CDWR 2007, Webber et al. 2007, Adams et al. 2003, Moser and Mesa 2009, USFWS 2010).
- Confidence: medium — peer-reviewed literature review (compilation, not primary measurement). Higher reliability than USFWS-2024-mediated citation since the chain is now direct.

### USFWS-2024
**US Fish and Wildlife Service. (2024). Passage Guidelines for Select Native Fishes of the Pacific Northwest. Version 1.0, September 2024.** Vancouver, Washington: Pacific Region R1.
- Local copy: `knowledge/species/general/fws-r1-fish-passage-guidelines-final-9-25-24_0.pdf` (uploaded 2026-05-15 ahead of subtask 53; first comprehensively mined in subtask 54).
- Status: USFWS Region 1 regulatory guidance document, September 2024. Authoritative current-state PNW federal fish-passage standard. Focuses on Bull Trout, Pacific Lamprey, White Sturgeon, and small-bodied native fishes; Chinook salmon appears as a comparison species in Table 1 (the published-swim-speed table that anchors PNW design practice).
- Verified content (subtask 54, 2026-05-15):
  - **Table 1 — adult Chinook salmon swim-performance + body-size requirements** (rows for `Chinook Salmon¹`, attribution Matica 2020): Cited Jumping = Y; **Measured/Obs Jump Height = 2.13 m**; **Minimum Flow Depth = 0.37 m**; Sustained (>200 min, Beamish 1978) = 1.04 m/s; **Prolonged (20 s to 200 min) = 3.12 m/s**; **Burst (<20 s) = 6.83 m/s**.
  - Beamish (1978) swim-mode taxonomy adopted as the standard (sustained / prolonged / burst). FishFlow's existing thresholds (Bell-1991-anchored, cruising / sustained / darting) map: Bell sustained ≈ Beamish prolonged; Bell darting ≈ Beamish burst.
- Used by:
  - `knowledge/species/chinook/adult/thresholds.json` — `depth_thresholds_m.min_swimming_depth = 0.37 m` (subtask 54, 2026-05-15; reattributed from `engineering-convention` to USFWS-2024 Table 1 / Matica 2020 — **resolves the subtask 50 `_provisional` flag**; value revised 0.60 → 0.37 m).
  - `knowledge/species/chinook/adult/thresholds.json` — `depth_thresholds_m.jump_height_max = 2.13 m` (NEW `_proposed: true` entry; subtask 54, 2026-05-15; not yet engine-consumed — verdict_engine integration deferred to future biology subtask + non-vertical-slot template integration).
  - **Multi-species scaffold (2026-05-15)** — primary data source for 10 newly-created PNW species threshold files:
    - `knowledge/species/bull_trout/{adult,juvenile}/thresholds.json` (Matica 2020 + Mesa et al. 2008 + Mesa and Weiland 2004)
    - `knowledge/species/white_sturgeon/{adult,juvenile}/thresholds.json` (Matica 2020 + CDWR 2007 + Webber et al. 2007 + USBR and CDWR 2018)
    - `knowledge/species/pacific_lamprey/{adult,juvenile}/thresholds.json` (Matica 2020 + Table 2 LTW 2022a + Moser and Mesa 2009 + Mesa et al. 2003b + Sutphin and Hueth 2010)
    - `knowledge/species/mountain_whitefish/adult/thresholds.json` (Katopodis and Gervais 2016)
    - `knowledge/species/speckled_dace/adult/thresholds.json` (Aedo et al. 2009)
    - `knowledge/species/mottled_sculpin/adult/thresholds.json` (Aedo et al. 2009)
    - `knowledge/species/longnose_dace/adult/thresholds.json` (Aedo et al. 2009)
    - `knowledge/species/redside_shiner/adult/thresholds.json` (Aedo et al. 2009)
    - `knowledge/species/riffle_sculpin/adult/thresholds.json` (Matica 2020)
    - `knowledge/species/warner_sucker/adult/thresholds.json` (Scheerer and Clements 2013)
  - Corroborates `burst_swim_max = 6.7 m/s` (FishFlow value within 1.9% of USFWS-2024 / Matica-2020's 6.83 m/s) and informs the swim-speed `source_note` on `sustained_swim_max` (DISCREPANCY surfaced: USFWS-2024 / Matica-2020 prolonged = 3.12 m/s vs FishFlow's Bell-1991-anchored 2.0 m/s — surfaced as Question for Nate in `_audit_note_subtask54.md`).
- Confidence: medium for the chinook-specific values in Table 1 — USFWS Region 1 regulatory standard is peer-reviewed-equivalent; Matica 2020 underlying citation is a peer-reviewed literature compilation (not primary measurement). Locally archived USFWS PDF (full text); underlying Matica 2020 paper not locally archived (San Francisco Estuary and Watershed Science 18(3); open access at sfestuary.org).

### Webb-Cotel-2010
**Webb, P.W., & Cotel, A.J. (2010). "Turbulence: does vorticity affect the structure and shape of body and fin propulsors?"** *Integrative and Comparative Biology* 50(6): 1155–1166. DOI: 10.1093/icb/icq020.
- Local copy: `knowledge/species/general/Turbulence- Does Vorticity Affect... -- doi 10_1093-icb-icq020 ...pdf` (uploaded by Nate 2026-05-14; clean copy supersedes the XRef-corrupt journal-volume PDF previously archived. The corrupt PDF blocked subtask 20 / 22 / 50 verification attempts; the clean copy extracts fully via pdftotext, 1081 lines).
- Status: peer-reviewed review article in *Integrative and Comparative Biology* (the Society for Integrative and Comparative Biology's flagship journal). Synthesises Webb's swimming-biomechanics canon + Cotel's fluid-mechanics expertise on fish-vorticity interactions.
- Verified content (subtask 52, 2026-05-14):
  - **Stability-loss reference vorticity: 10 s⁻¹** for a 10 cm reference fish in an eddy of R = 5 cm (R/L = 0.5). Cited to Tritico (2009) PhD dissertation. Verbatim: *"Based on Tritico (2009), consider a reference eddy at which fishes lose control of stability, with R of 5 cm and vorticity equal to 10 per second"* (lines 585–587 of the extracted text). The full physical-model section (lines 564–600) frames this as a boundary-condition exploration of fish/eddy interaction.
  - **Destabilizing eddy-size range: R ∈ [0.25L, 0.5L]** of fish total length. Verbatim (lines 511–516): *"In contrast to positive impacts of eddies on fishes, those with R of the order of 0.25L–0.5L can decrease swimming speed, increase metabolic rate, and may lose control in spills (Pavlov 2000; Odeh et al. 2002; Enders et al. 2003; Lupandin 2005; Webb et al. 2010; Tritico and Cotel 2010)."* The body-length-relative criterion does the species-scaling on eddy SIZE.
  - **Positive-impact eddy-size range: R ∈ [0.15L, 0.25L]** of fish total length (Kármán-gait drafting). Verbatim (lines 498–501): *"Fish can draft between the eddies of such a Kármán vortex street comprising eddies with R = 0.15L–0.25L, using few swimming motions and with reduced energy expenditure; this special swimming pattern is now known as the Kármán gait (Liao et al. 2003)."*
  - **Size-scaling caveat** (lines 537–553): the paper notes that 'failure of control occurs when momentum of the impulse and circulation of eddies in the flow reach the same order of magnitude as those of a fish (Cotel and Webb 2010). Therefore eddy/fish ratios of momentum, impulse, forces, and energy are more appropriate measures of size of eddies.' The paper does not quantitatively resolve how vorticity tolerance scales with body size beyond the body-length-relative eddy-size criterion. Subtask 52 chose **interpretation (a)** — vorticity threshold transfers across body size via the body-length-relative eddy-size criterion — with the size-scaling ambiguity surfaced as a Question for Nate in `docs/threshold_source_audit_adult_chinook_2026-05-14.md`.
- Used by:
  - `knowledge/species/chinook/adult/thresholds.json` — `turbulence_thresholds.vorticity_threshold_per_s = 10.0 s⁻¹` (subtask 52, 2026-05-14; reattributed from engineering-convention; value revised 8.0 → 10.0 under interpretation (a) of the Webb-Cotel framework).
  - `knowledge/species/chinook/juvenile/thresholds.json` — `turbulence_thresholds.vorticity_threshold_per_s = 10.0 s⁻¹` (subtask 52, 2026-05-14; reattributed from engineering-convention; value revised 5.0 → 10.0 under same interpretation (a)). The juvenile case has a stronger empirical anchor than the adult — Webb-Cotel's 10 cm reference fish is near-size to juvenile chinook's 7.5 cm typical fork length.
- Confidence: medium for the 10 s⁻¹ stability-loss reference (peer-reviewed review article citing primary experimental work by Tritico 2009; the size-scaling extrapolation from the 10 cm reference fish to adult chinook FL 85 cm carries the ambiguity noted above). Higher confidence for the juvenile rule (smaller extrapolation) than the adult rule (8.5× extrapolation), though both carry `medium` to keep the rule's confidence field aligned across species. **Tritico (2009) thesis acquisition attempted at subtask 52 time** (Webb-Cotel-2010 references list: "Tritico H. 2009. The effects of turbulence on habitat selection and swimming kinematics of fishes. PhD Dissertation. Ann Arbor, MI: University of Michigan."); UMich DeepBlue / Google Search WebFetch returned HTTP 403 — non-blocking per spec, Webb-Cotel-2010 citation stands on its own. Future biology-specialist subtask could attempt thesis acquisition via ProQuest / direct request to the Cotel Lab.

---

## Pending sources for future scope

Add entries here whenever you spot a source we'll need eventually but aren't yet citing. Organized by category. When expanding scope, move entries up to Active.

### Outlet-attraction width factor (`outlet_attraction.width_min_fork_length_factor`)

- **Current value:** 0.30 × fork_length (= 0.255 m for adult chinook FL=0.85 m typical). **Subtask 53 (2026-05-15) RESHAPED** from `width_min_factor_slot_width: 1.0` (slot-relative, physically impossible to clear due to vena contracta) to `width_min_fork_length_factor: 0.30` (fork-length-relative, biology-anchored to NMFS-2023 §5.2.2.6 chinook minimum slot width + Wang-2010 vena contracta). The new value is a defensible biological heuristic but the asterisk stays.
- **Provisional flag:** `_provisional: true` retained on the rule in `knowledge/species/chinook/adult/thresholds.json` (set in subtask 41, 2026-05-13; preserved through subtask 53 reshape per spec hard constraint — biological heuristic without direct peer-reviewed measurement of 'jet width at outlet for chinook attraction detection').
- **Asterisk surface:** Drivers carry `(*width threshold provisional, pending source review)` in their `location_hint` until this entry resolves.
- **Subtask 53 literature pass** (durable report at `docs/biology_research/attraction_band_width_2026-05-15.md`):
  - **NMFS-2023 §5.2.2.6 p.49–50** (the strongest peer-reviewed-equivalent anchor for chinook attraction width): minimum vertical-slot entrance width for large Chinook = 1.25 ft = **0.381 m**. Weaver et al. (1976) cited: Chinook PREFERRED 3.9-ft entrances over 1.5-ft entrances under 8 ft/s constant velocity + lighted conditions. NMFS gives MIN (0.381 m) and PREFERRED (1.189 m) — the threshold is set against MIN (rule fails sub-minimum chambers); preference informs design optimization beyond the rule's pass/fail line.
  - **Bell-1991 §31 p.31.1** (culvert entrances): cc=0.9 vena contracta engineering convention. Wang-2010 cc=0.67-0.89 PIV-measured for slot orifices. The jet at the outlet face contracts to 67-90% of slot width geometrically — confirms Nate's pushback that asking for a band ≥ slot width AT THE OUTLET is physically dubious.
  - **Hameed-2021** (33-paper VSF systematic review): NO quantitative attraction-band-width threshold; explicit gap in the field.
  - **Larinier-2002** (Denil/Fatou/baffle fishways): channel widths 0.80-1.00 m for large salmonids — but these are CHANNEL widths (pass interior), not jet-width-at-outlet thresholds. Different fishway geometry family.
  - **Castro-Santos-2005** + **FIThydro wiki**: no jet-width-at-outlet threshold.
  - **k=0.30 derivation**: NMFS chinook min slot 0.381 m × Wang-2010 vena contracta cc=0.67 (lower bound) / adult chinook FL 0.85 m = 0.30.
- **What would close the provisional flag** (future biology subtask):
  - Direct peer-reviewed measurement of jet width at outlet (PIV / ADV) correlated with chinook attraction detection events
  - Wu-1999 PIV data (locally inaccessible; ASCE paywall) measures jet trajectories and may include outlet-face widths
  - Puertas-2004 PIV data (locally inaccessible; ASCE paywall) for the same metric
  - Marriner-2016 field ADV data on the Vianney-Legendre fishway (Quebec) — open-access at fecpl.ca/wp-content/uploads/2016/01/Adam-et-al-2016.pdf — may include attraction-band-width measurements correlated with passage rates
- **Alternative considered + rejected (subtask 53)**: Nate's intuition of "2 × body width" → `width_min_fork_length_factor: 0.20` (= 2 × 0.10 × FL, assuming body_width ≈ 0.10 × FL salmonid allometric). This gives 0.170 m for adult chinook — BELOW the NMFS-anchored 0.255 m and would pass sub-NMFS-minimum chambers. Surfaced as Question for Nate in `_audit_note_subtask53.md`; if Nate redirects, the formula stays FL-relative and only the coefficient changes (single-line edit).
- **Action when resolved:** remove `_provisional: true` from the rule in `thresholds.json` AND remove this entry from this Pending section. Drivers will then stop emitting the asterisk note automatically.

### Adult chinook TKE-tolerance threshold (`turbulence_thresholds.tke_tolerable_max`)

- **Current value:** 0.20 m²/s² (engineering-convention; no chinook-adult peer-reviewed anchor).
- **Provisional flag:** `_provisional: true` on the rule in `knowledge/species/chinook/adult/thresholds.json` (set in subtask 50, 2026-05-14).
- **Asterisk surface:** Drivers carry `(*threshold provisional, pending source review)` in their `location_hint` until this entry resolves.
- **What to look for in a source review:**
  - **Smith-2005** (Smith DL, Brannon EL, Odeh M. 2005. *Response of juvenile rainbow trout to turbulence produced by prismatoidal shapes.* Trans. Amer. Fish. Soc. 134: 741–753) — cited by Lacey-2012 as the underlying experimental source for juvenile-rainbow-trout TKE behavioral response; not locally available, would need direct journal access
  - **Smith-2006** (Smith DL, Brannon EL, Shafii B, Odeh M. 2006. *Use of the average and fluctuating velocity components for estimation of volitional rheotactic behavior.* Trans. Amer. Fish. Soc. 135: 431–441) — companion paper
  - Any chinook-specific lab study reporting TKE-driven avoidance / fall-back behavior across the adult body-length range (700–1000 mm)
  - PIV / ADV measurements in real or scaled vertical-slot fishways correlated with passage-failure events
- **Defenders if no peer-reviewed value emerges:** Lacey-2012 (now locally read at `knowledge/species/general/2011Lacey_etal..pdf`) explicitly notes "maximum turbulence levels obtained in laboratory experiments may not be sufficient to evoke a particular behavioural response, especially for larger fish" — recognising the gap FishFlow's value spans. The 0.20 m²/s² literal is FishFlow-author synthesis at 4× the juvenile 0.05 m²/s² value, biased to the upper end of plausibility for body-length-scaling (mass^0.5 for 850/75 mm FL gives ~3.4× ratio; 4× is conservative). Hameed-2021 (`validation/Hameed_2021_vertical_slot_review.pdf`) and KLM-CMF2017 are hydraulic-design reviews, not biology-tolerance papers, and contain no salmonid-specific TKE-tolerance number.
- **Action when resolved:** remove `_provisional: true` from the rule in `thresholds.json` AND remove this entry from this Pending section. If a peer-reviewed value is found that differs from 0.20 m²/s² by more than 20%, surface as a `Question for Nate` per the subtask-50 audit protocol — value changes require biology-specialist sign-off, not a source-review subtask.

### Adult chinook anaerobic-capacity burst-event budget (`energy_budget.fishway_traversal_burst_count_max`)

- **Current value:** 5 burst-events (engineering-convention; order-of-magnitude FishFlow-author synthesis from underlying glycogen-depletion physiology).
- **Provisional flag:** `_provisional: true` on the rule in `knowledge/species/chinook/adult/thresholds.json` (set in subtask 50, 2026-05-14).
- **Asterisk surface:** Drivers carry `(*threshold provisional, pending source review)` in their `location_hint` until this entry resolves.
- **What to look for in a source review:**
  - Derivation combining Castro-Santos-2005's analytical framework (lnT = a + bU_s; U_opt; U_fcrit) + Brett-1964 Table III anaerobic recovery time (~190 min for yearling sockeye at 5–24 °C) + Bell-1991 §34 per-pool travel time (2.5–4 min) to compute an attempts-to-exhaustion bound for chinook adults
  - Any field study correlating fall-back rates with cumulative burst-event count across a multi-pool ladder
  - **Hammer, C. (1995). Fatigue and exercise tests with fish.** Comparative Biochemistry and Physiology Part A 112(1): 1–20 (listed in this file's Pending "For other Pacific salmonids") may have applicable salmonid fatigue-cycle data
- **Defenders if no peer-reviewed value emerges:** Subtask 23 full-paper verification (2026-05-07) confirmed that Bell-1991, Castro-Santos-2005, and Brett-1964 collectively contain NO cumulative-burst-event budget rule — only single-attempt fatigue and recovery times. The 3–10 event order-of-magnitude bound is defensible from the underlying glycogen-cycle physiology (fewer than ~3 clearly tolerable; more than ~10 clearly risks exhaustion); the specific cutoff at 5 is an engineering-convention midpoint without peer-reviewed anchor.
- **Action when resolved:** remove `_provisional: true` from the rule in `thresholds.json` AND remove this entry from this Pending section. If a peer-reviewed cumulative-event rule emerges with a value materially different from 5, surface as a `Question for Nate` per the subtask-50 audit protocol.

### Adult chinook pocket area-ratio cutoff (`pocket_count_minimum.filter_params.area_ratio_too_uniform_cutoff`)

- **Current value:** 0.7 (engineering-convention; no peer-reviewed adult-salmonid minimum spatial-velocity-gradient anchor).
- **Provisional flag:** `_provisional: true` on the `pocket_count_minimum` rule in `knowledge/species/chinook/adult/thresholds.json` (set in subtask 51, 2026-05-14). The flag covers the area-ratio cutoff specifically; the tier-target decision (verdict scores broader tier) has citation backing from Bell-1991 + NMFS-2023 and is not provisional.
- **Asterisk surface:** Drivers carry `(*threshold provisional, pending source review)` in their `location_hint` until this entry resolves.
- **What to look for in a source review:**
  - Peer-reviewed data on minimum spatial-velocity-gradient required for an adult salmonid to recognise and use a slow region as a resting pocket vs swimming through it
  - PIV / ADV measurements correlating fish-resting behavior with the velocity contrast between the resting region and its surroundings
  - Lateral-line-mechanosensation literature on the velocity-gradient sensitivity threshold (Coombs & Montgomery 1999; Bleckmann & Zelick 2009) — relevant if "fish detect velocity contrast via lateral line" is the underlying mechanism
- **Defenders if no peer-reviewed value emerges:** Engineering intuition. A true biology-pocket has a velocity gradient — slow core surrounded by faster flow that fish navigate through and rest behind. If `strong_area / broader_area > 0.7` the strong and broader regions are nearly identical (no gradient); fish in flat slow zones (near-wall buildup, inlet developing-flow, outlet wakes) wouldn't recognize the area as shelter. The 0.7 cutoff is the midpoint of the [0.6, 0.8] biology-judgment range; below 0.6 there's clear gradient (strong core much smaller than broader envelope), above 0.8 the regions are nearly identical.
- **How to disable the filter:** Set `area_ratio_too_uniform_cutoff` to any value ≥ 1.0 (the ratio is bounded above by 1.0 since strong cells are a subset of broader cells; a cutoff ≥ 1.0 means the comparison never fires). The ratio is still computed per pocket as a diagnostic.
- **Action when resolved:** remove `_provisional: true` from `pocket_count_minimum` in `thresholds.json` (note: leaves the rule non-provisional only if no other provisional component of the same rule exists — currently this is the only one) AND remove this entry from this Pending section.

### Chamber-categorizer hyperparameters (`fishflow/metrics/categorizer.py`)

ML-engineer-owned hyperparameters in the deterministic chamber-type categorizer (subtask 45, 2026-05-14). These are NOT thresholds.json values — the categorizer is a model on top of biology data, not a biology rule itself. Each hyperparameter has an engineering-judgment value chosen at categorizer design time; surfacing them here keeps the source-discipline audit trail consistent with the biology rules' provisional-source pattern.

- **`OFFSET_THRESHOLD_RATIO = 0.2`** — jet-centerline-offset cutoff for `centerline_jet` vs `offset_jet` subtype (as a fraction of `pool_y_extent_m`).
  - **Closest literature anchor:** Hameed-2021 §3 cites Li et al. (2018) for three flow-pattern regimes (FP1 wall-jet at P/B=0.1, FP2 center-jet at P/B=0.25, FP3 opposite-wall jet at P/B=0.5) — the P/B ratio is the controlling parameter for jet position, but Hameed-2021 does not codify a categorical "centered vs offset" threshold.
  - **What to look for:** PIV / numerical-CFD studies that report jet-axis offset distributions for vertical-slot fishways under varied P/B ratios; any peer-reviewed value for the offset/pool-width fraction that distinguishes "centered" from "offset" jet trajectories.
  - **Defenders if no source emerges:** Engineering judgment. The P/B=0.25 (FP2) center-jet regime in Li et al. (2018) suggests the categorical break is around the inner-quarter of the pool y-extent; 0.2 is a slight buffer below 0.25.
  - **Action when resolved:** update `OFFSET_THRESHOLD_RATIO` in `categorizer.py` if the literature anchor differs >25% from 0.2; remove this bullet from the Pending entry.

- **`HETEROGENEITY_RATIO_THRESHOLD = 2.0`** — V_p95 / V_mean per-pool threshold for the jet-presence proxy when `jet_count == 0`.
  - **Closest literature anchor:** Hameed-2021 §3 cites Wu et al. (1999, pattern 1): *"the maximum velocity values that are measured in the jet through the pool was higher than the one measured in a plane jet"* — qualitative anchor for V_max ≫ V_mean in vertical-slot fishways.
  - **What to look for:** PIV / numerical-CFD studies reporting V_max / V_mean (or V_p95 / V_mean) distributions for confirmed vertical-slot fishways across slope + Q variations; a peer-reviewed cutoff that distinguishes "jet-dominated" from "uniformly-bulk-flow" chamber regimes.
  - **Defenders if no source emerges:** Engineering judgment. A 2× ratio is the lower end of "concentrated jet structure" — any well-formed jet propagating into a pool body produces V_p95/V_mean ≥ 2; below 2× the flow is closer to uniform plug flow with no discrete jet (Larinier-2002 Ch.6 §1 describes that regime as the failure mode where "the fishway acts as a mini-pool pass").
  - **Plumbing context:** This fallback proxy exists because the adult-chinook `attraction_flow_min` rule moved to `patch_attraction` in subtask 41 — the feature_predicate jet detector that populates `PoolDescriptor.jet_count` no longer fires for adults. A future biology subtask could restore a feature_predicate adult-chinook jet rule (in addition to the patch_attraction rule); the heterogeneity proxy would then become a backup rather than the primary signal.
  - **Action when resolved:** update `HETEROGENEITY_RATIO_THRESHOLD` if a peer-reviewed anchor differs >25% from 2.0; remove this bullet from the Pending entry.

- **`TKE_BOUND_FACTOR = 1.0`** — multiplier on species `tke_tolerable_max` for the chamber-aggregate TKE-bound criterion.
  - **Closest literature anchor:** Larinier-2002 Ch.6 §1 frames vertical-slot fishways as the canonical efficient-energy-dissipation class; the species TKE bound (currently `_provisional` for adult chinook per the Smith-2005/2006 Pending entry above) is the biology-side tolerance signal. The 1.0 multiplier says: "if the chamber's 95th-percentile TKE is at or above the species tolerance bound, the chamber is no longer biologically operative as a vertical-slot."
  - **What to look for:** PIV / numerical-CFD turbulence-intensity distributions for vertical-slot fishways; literature on the chamber-aggregate-vs-rule-driver TKE relationship.
  - **Defenders if no source emerges:** Engineering judgment. The choice of 1.0 (rather than 0.5 or 2.0) is conservative — it matches the biology threshold's "tolerable" framing without adding additional safety margin.
  - **Coupling note:** This hyperparameter inherits the provisional status of `turbulence_thresholds.tke_tolerable_max` itself (see "Adult chinook TKE-tolerance threshold" Pending entry above). When the biology threshold is resolved, the chamber-bound multiplier should be re-reviewed in tandem.
  - **Action when resolved:** update `TKE_BOUND_FACTOR` if the biology-side TKE resolution motivates a different scaling; remove this bullet from the Pending entry.

**Cross-cut:** All three hyperparameters surface as module-level constants in `fishflow/metrics/categorizer.py` for sensitivity analysis. Confidence-band cutoffs (`CONFIDENCE_HIGH_CUTOFF=0.75` etc.) are intentionally NOT flagged provisional — they're the categorizer's confidence-labeling rubric, not biology values. Tuning rationale: `fishflow/_audit_note_subtask45.md` §confidence-bands.

### Adult chinook minimum-swimming-depth threshold — RESOLVED (subtask 54, 2026-05-15)

Subtask 54's comprehensive chinook biology refresh closed this Pending entry. USFWS-2024 Table 1 (citing Matica 2020) gave a directly-citable peer-reviewed-equivalent value: **0.37 m** for adult Chinook minimum flow depth. The rule's `_provisional: true` flag was removed; the value was revised from the prior 0.60 m engineering-convention heuristic to the USFWS-codified 0.37 m. See the USFWS-2024 Active source entry above for the full citation chain.

### Webb-Cotel-2010 — superseded by Active entry above (subtask 52, 2026-05-14)

Clean PDF obtained 2026-05-14 (Nate uploaded an Anna's Archive copy); the verification-pending entry that previously lived here is retired. **Active source entry above** for Webb-Cotel-2010 documents the verified findings + the verbatim 10 s⁻¹ stability-loss reference + the body-length-relative eddy-size ranges. The adult and juvenile `vorticity_threshold_per_s` rules were reattributed from `engineering-convention` to `Webb-Cotel-2010` in subtask 52 (value revised 8.0 → 10.0 adult, 5.0 → 10.0 juvenile under interpretation (a)).

### Source-attribution audit — Bell-1991 / Brett-1964 / Brett-1965 / Castro-Santos-2005 (subtask 22, fully verified 2026-05-07)

After full-paper / full-handbook verification of all four sources (user uploaded the missing PDFs to `knowledge/species/general/` on 2026-05-07), the FishFlow source-attribution chain for adult chinook velocity values is now traced to **Bell-1991 Chapter 6 Exhibit A** as the actual primary source. Subtask 22 verified each value directly against Bell's relative-swimming-speeds chart (page 6.3):

| FishFlow value (adult chinook) | Bell-1991 Ch 6 chart range | Match | Currently cited as | Subtask 23 action |
|---|---|---|---|---|
| `burst_swim_max = 6.7 m/s` | darting 8–22 ft/s (top = 22 ft/s ≈ 6.7 m/s) | ✓ top of darting | Castro-Santos-2005 | **Reattribute to Bell-1991 §6 Exhibit A p.6.3** |
| `sustained_swim_max = 2.0 m/s` | sustained 4–8 ft/s (2.0 m/s ≈ 6.6 ft/s) | ✓ within sustained | Bell-1991 | Confirmed (correct lineage) |
| `critical_swim_speed_ucrit = 3.5 m/s` | lower darting (11.5 ft/s) | ✓ U_crit conventional | Castro-Santos-2005 | **Reattribute to Bell-1991 §6 Exhibit A p.6.3** |
| `fishway_traversal_burst_count_max = 5` | NOT in Bell-1991 (no cumulative-event rule) | ✗ unsourced | Castro-Santos-2005 | **Reclassify to engineering-convention with source_note** |
| `design_max_in_pool = 0.30 m/s` | Ch 34 p.34.4 "resting-pool velocity ≤ 1 fps" | ✓ deeper primary | NMFS-2023 §5.9.2.3.3 | NMFS attribution OK; Bell-1991 is deeper primary source |

**Bell-1991 is now confirmed as the engineering-handbook compilation source for FishFlow's adult chinook velocity values.** Bell uses the three-mode taxonomy (cruising / sustained / darting) that FishFlow's swim-mode framework matches; Bell's Exhibit A page 6.3 chart is the canonical compilation drawn from 62 references including Pacific-salmon field migration studies (Paulik & DeLacy 1957, 1958) and Brett's lab work (Brett 1958, 1965, 1967; Brett & Glass 1973). Bell-1991 also predates and is the deeper primary source for NMFS-2023's resting-pool velocity criterion (≤ 1 fps = 0.305 m/s) used by subtask 18.

**Castro-Santos-2005 contributes the analytical framework** (lnT = a + bU_s; U_opt; U_fcrit) and the volitional-measurement methodology, citable when subtask 23 or 24 uses the framework directly. The paper does NOT supply chinook-specific values; full-paper verification (2026-05-07) confirmed those come from Bell-1991. Castro-Santos-2005 stays valid in Active sources for the framework contribution.

**Brett-1964 is the original source of the U_crit concept** (page 1201 explicitly defines "critical swimming speed" via fatigue-curve threshold). Yearling sockeye, not chinook; chinook-adult extrapolation goes through Bell-1991's Exhibit A compilation.

**Brett-1965 supplies body-size sustained-speed scaling** (8-inch sockeye = 4.1 BL/s; 24-inch = 2.5 BL/s). Adult chinook extrapolates to ~1.7 m/s sustained — close to Bell-1991's 2.0 m/s value, with chinook's larger size and stronger swimming providing the upward refinement.

### Castro-Santos-2005 — attribution gap CLOSED via full-paper verification (subtask 22, 2026-05-07)

The Castro-Santos-2005 entry under "Active sources" above is currently cited by adult chinook `burst_swim_max = 6.7 m/s`, `critical_swim_speed_ucrit = 3.5 m/s`, and `fishway_traversal_burst_count_max = 5 burst-events`. Subtask 22 (2026-05-07) WebFetched the published abstract and then read the full paper (uploaded as `knowledge/species/general/TedCastroSantosJEB2005.pdf`):

- The paper's study species are **non-salmonid** (American shad, alewife, blueback herring, striped bass, walleye, white sucker) — NOT chinook.
- **What Castro-Santos-2005 actually contributes** (full-paper verified): the distance-maximizing analytical framework (lnT = a + bU_s; U_opt; U_fcrit) plus empirical coefficients for 6 non-salmonid species (Table 2). One salmonid reference: figure 1 illustrative example using Bainbridge-1960 rainbow trout coefficients (a=3.73, b=−0.37). The paper IS legitimately citable for the *framework*; subtask 23 or 24 can use the U_opt / U_fcrit machinery directly with this paper as the citation.
- **What Castro-Santos-2005 definitively does NOT contain** (full-paper verified): the 6.7 m/s adult chinook burst velocity, the 3.5 m/s U_crit, the 5-event burst budget, or any mass^X anaerobic-capacity scaling exponent. The specific chinook values currently cited as "Castro-Santos-2005" in `knowledge/species/chinook/adult/thresholds.json` are over-claims.
- **The likely real attribution chain** (sources Castro-Santos-2005 cites, but FishFlow has not locally verified): **Brett-1964** ("The respiratory metabolism and swimming performance of young sockeye salmon", J. Fish. Res. Bd. Canada 21: 1183–1226) + **Brett-1965** ("The swimming energetics of salmon", Sci. Am. 213: 80–85) for chinook-applicable burst / U_crit values; **Bell-1991** USACE handbook for the engineering 5-event budget; **Bainbridge-1960** ("Speed and stamina in three fish", J. Exp. Biol. 37: 129–153) for the rainbow-trout coefficients used as Castro-Santos-2005's salmonid example. None of these are locally available.
- **Subtask 23 action**: obtain Brett-1964 / Brett-1965 / Bell-1991 to verify the chinook-specific values, or reclassify the threshold source attributions to engineering-convention with source_note citing the chain. The Castro-Santos-2005 source_id remains valid for the Active source entry above (the framework is legitimately Castro-Santos's contribution) — only the *specific chinook value* attributions need revision.

### For adult chinook jet biology (deferred from subtask 19a `attraction_flow_min._future_biology_extension`)

Subtask 19a's `attraction_flow_min` feature_predicate uses an engineering-only jet coherence filter (`min_area_factor_slot_cross_section = 0.5`). The biological factors that would refine jet validity are deferred to a future biology-specialist subtask:

- **Lateral-line detection range** for adult chinook — how far perpendicular to a jet centerline an adult can sense the velocity gradient. Existing references on lateral-line mechanosensation in salmonids (Coombs & Montgomery 1999, Bleckmann & Zelick 2009) but no chinook-adult-specific calibration we've sourced. Field-validation sparse.
- **Search-behavior radius** — how far from a passage structure adults search before giving up and falling back. Population-specific; varies with motivation (sexual maturity, fall-back history). No canonical citation.
- **Velocity-gradient sensitivity** — sharpness of jet edge matters for attraction (sharp gradients = clearer cue). Lab evidence in Liao 2007 review but not quantified for chinook adults.

When sourced and integrated, these factors would extend the jet coherence filter beyond pure spatial area to a biology-aware filter (e.g., "jet must extend ≥ X m from entrance face AND have edge gradient ≥ Y per m AND be within Z m of the channel boundary fish would search along"). Currently parameterized only by area_factor as engineering convention.

### For other Pacific salmonids (steelhead, coho, sockeye, pink, chum)

- **Powers, P.D. & Orsborn, J.F. (1985). Analysis of barriers to upstream fish migration.** Bonneville Power Administration. — Burst speed / leap height for adult salmonids generally.
- **Hammer, C. (1995). Fatigue and exercise tests with fish.** Comparative Biochemistry and Physiology Part A, 112(1), 1–20. — Fatigue / sustained-swim modeling.
- **WDFW Fish Passage Design Manual (current revision).** Washington Department of Fish and Wildlife. — State-level design guidance, often more conservative than NMFS for certain species.

### For Pacific lamprey (a major v1.0+ species — different swim mechanics entirely)

- **Mesa, M.G., Bayer, J.M., & Seelye, J.G. (2003). Swimming performance and physiological responses to exhaustive exercise in radio-tagged and untagged Pacific lampreys.** Transactions of the American Fisheries Society, 132(3), 483–492.
- **Keefer, M.L., Caudill, C.C., et al. (2013). Variation in migration timing and swimming performance of Pacific lamprey at fish passage facilities.** USGS Idaho Cooperative Fish & Wildlife Research Unit.

### For sturgeon (white sturgeon, green sturgeon — Sacramento / Columbia)

- **Cheong, T.S., Kavvas, M.L., & Anderson, E.K. (2006). Evaluation of adult white sturgeon swimming capabilities and applications to fishway design.** Environmental Biology of Fishes, 77, 197–208.
- **NMFS Sturgeon Passage Design Guidance** (when published; not aware of a current standalone document).

### For pool-and-weir geometry (second template after MVP)

- **Larinier, M. (2002). Pool fishways, pre-barrages and natural bypass channels.** Bulletin Français de la Pêche et de la Pisciculture, 364 (Suppl.), 54–82.
- **Rajaratnam, N., Van der Vinne, G., & Katopodis, C. (1986). Hydraulics of vertical slot fishways.** Journal of Hydraulic Engineering, 112(10), 909–927. — Originally vertical-slot but provides comparative pool dynamics.

### For denil ladder geometry

- **Katopodis, C., Rajaratnam, N., Wu, S., & Tovell, D. (1997). Denil fishways of varying geometries.** Journal of Hydraulic Engineering, 123(7), 624–631.
- **Larinier, M. (2002). Baffle fishways.** Bulletin Français de la Pêche et de la Pisciculture, 364 (Suppl.), 83–101.

### For free-surface modeling (when we move beyond depth-averaged 2D)

- **OpenFOAM `interFoam` user documentation.** OpenFOAM Foundation. — Free-surface VoF solver for water/air.
- **Rusche, H. (2002). Computational fluid dynamics of dispersed two-phase flows at high phase fractions.** PhD thesis, Imperial College London. — Background for VoF methods.

### For carbon-aware compute routing (v1.0+ headline feature)

- **Electricity Maps API documentation.** electricitymaps.com — Real-time grid carbon intensity by region.
- **Google's "Follow the Sun" carbon-aware computing** — published case studies on routing batch workloads to greener regions.
- **AWS Customer Carbon Footprint Tool documentation.**

### For Canadian regulatory context (cross-border species)

- **DFO (Fisheries and Oceans Canada). Fisheries Productivity Investment Policy & Fish Passage Guidelines.** — Equivalent of NMFS docs for Canadian waters.

### For agricultural / culvert fish passage (potential adjacent market)

- **WDFW Water Crossing Design Guidelines (2013).** — Stream-simulation culvert design, applies to lots of small-stream passage.
- **NRCS Stream Simulation: An Ecological Approach to Providing Passage for Aquatic Organisms at Road-Stream Crossings (2008).** USDA / Forest Service.

---

## Pending verification

Sources we've referenced provisionally but need a real citation pulled before production use. Anything in here longer than 30 days is a problem — chase it down.

(none currently — added when we have unresolved source questions)
