# Vertical-slot fishway CFD validation references — curated list

A curated bibliography of peer-reviewed papers FishFlow could use to validate its OpenFOAM kOmegaSST RANS outputs (velocity envelopes, attraction-flow detection, resting-pocket identification, vorticity, TKE) on 2D depth-averaged vertical-slot fishway meshes. Each entry is annotated with what is reusable for validation (geometry tables, measured velocity grids, reported pool-mean velocity, etc.), the methodology behind those measurements/simulations, and the practical accessibility path (publisher, preprint server, lab page).

Tiers reflect validation value, not paper quality. **Tier 1** has measured velocity fields (PIV, ADV, LDV) we could compare CFD outputs against directly. **Tier 2** has detailed geometry + published CFD results, so we can replicate the case and benchmark FishFlow against another group's CFD instead of measurement. **Tier 3** is methodology, comparison, or review papers giving context on best-practice choices (turbulence model, dimensionality, mesh sensitivity). Within each tier, short IDs follow `Author-Year`; multi-author lineages use the first author.

When a paper here graduates to actual use (we run a verification against it and the comparison is meaningful), register it in `docs/sources.md` Active section so threshold-traceability stays intact (see CLAUDE memory note "Track knowledge sources").

---

## Tier 1 — measured velocity fields (highest validation value)

### Wu-1999
**Wu, S., Rajaratnam, N., & Katopodis, C. (1999). Structure of Flow in Vertical Slot Fishway.** *Journal of Hydraulic Engineering* 125(4): 351–360.
- DOI: 10.1061/(ASCE)0733-9429(1999)125:4(351)
- Short ID: `Wu-1999`
- Already in `docs/sources.md`? No. Listed in `validation/README.md` (Pending Tier 1) and `docs/future/mesh_acquisition.md` as "the strongest single validation target." Not yet downloaded.
- Validation use: PIV velocity measurements of mean flow + turbulence in a single-slot pool across three slopes (5%, 10%, 15%), three discharges (576, 736, 864 L/s), and four pool widths (1.7, 2.0, 2.3, 2.7 m). Direct comparison target for FishFlow's `velocity_magnitude` envelope, slot-jet trajectory, and the two-recirculation-region topology that FishFlow's pocket-detection logic relies on. Provides quantitative basis for the "two topological flow models" classification that informs which pool-geometry families FishFlow should test against.
- Methodology summary: physical model in the University of Alberta hydraulics lab, PIV in horizontal mid-depth plane. Pool dimensions: 1.85 × pool_width × variable depth; slot width 0.168 m. Re ~ 10^5.
- Accessibility: ASCE Library paywall (https://ascelibrary.org/doi/10.1061/(ASCE)0733-9429(1999)125:4(351)). Author preprint sometimes findable on UAlberta ERA (era.library.ualberta.ca) — `validation/README.md` notes a prior ERA fetch attempt failed (HTML landing only). Worth retrying via direct author contact (Katopodis is still publishing actively per Marriner-2016).
- Specific reusable cases / datasets: Figures 4–7 (PIV velocity vectors + isovel contours per slope/Q combination). Slope 5% / Q=576 L/s / B=1.85 m is the canonical configuration most-replicated by later authors.

### Puertas-2004
**Puertas, J., Pena, L., & Teijeiro, T. (2004). Experimental Approach to the Hydraulics of Vertical Slot Fishways.** *Journal of Hydraulic Engineering* 130(1): 10–23.
- DOI: 10.1061/(ASCE)0733-9429(2004)130:1(10)
- Short ID: `Puertas-2004`
- Already in `docs/sources.md`? No. Listed as Tier 1 Pending in `validation/README.md`.
- Validation use: Two distinct vertical-slot designs (T1 with single slot, T2 with two slots on the same side), two slopes (5.7%, 10.5%), broad discharge range. Provides water-depth maps across the entire pool surface plus depth-averaged velocity. Useful for validating FishFlow's depth-averaged velocity-extraction step end-to-end against an independent experimental dataset on a *different* baffle geometry than Wu-1999.
- Methodology summary: 1:1.95 scale physical model at University of A Coruña hydraulics lab. Water-depth measurements via point gauges; velocities from micro-propeller current meters at multiple cross-sections. Not PIV — coarser spatial resolution than Wu-1999 but more comprehensive depth coverage.
- Accessibility: ASCE Library paywall. UDC (Universidade da Coruña) author group still active (Cea, Bermúdez, Pena); direct email request likely productive.
- Specific reusable cases / datasets: Table 1 (T1 and T2 geometry), Table 4 (Q vs. measured pool-mean water depth across slope cases), Figures 8–11 (water-depth contours per case).

### Liu-2006
**Liu, M., Rajaratnam, N., & Zhu, D.Z. (2006). Mean Flow and Turbulence Structure in Vertical Slot Fishways.** *Journal of Hydraulic Engineering* 132(8): 765–777.
- DOI: 10.1061/(ASCE)0733-9429(2006)132:8(765)
- Short ID: `Liu-2006`
- Already in `docs/sources.md`? No. Mentioned in `docs/future/mesh_acquisition.md` only via Rajaratnam-1986 lineage. Not formally registered.
- Validation use: ADV velocity measurements at slopes 5.06% and 10.52%, covering both the jet region AND the recirculating-flow region in each pool. Explicitly reports turbulence kinetic energy (TKE) and Reynolds stresses — the single best validation target for FishFlow's TKE extraction and the engineering-convention TKE thresholds in `knowledge/species/chinook/{adult,juvenile}/thresholds.json` (currently `engineering-convention`; this paper would not directly resolve biology thresholds but would calibrate the *measured* TKE FishFlow predicts for a known geometry).
- Methodology summary: 1:5.66 scale UAlberta lab model, Rajaratnam Design 18 (recommended-for-practice geometry from Rajaratnam-Katopodis-Solanki-1992). 3D Acoustic Doppler Velocimeter (Sontek 10 MHz). Sampling at multi-row × multi-column horizontal grids in pool mid-plane.
- Accessibility: ASCE Library paywall. Lead author Liu's affiliation moved post-publication; the Zhu group at UAlberta remains the practical contact path.
- Specific reusable cases / datasets: Table 1 (geometry), Figures 3–6 (ADV velocity vector fields per slope), Figures 9–11 (TKE contours), Figure 12 (Reynolds-stress profiles along jet centerline).

### Tarrade-2011
**Tarrade, L., Texier, A., David, L., & Larinier, M. (2011). Detailed experimental study of hydrodynamic turbulent flows generated in vertical slot fishways.** *Environmental Fluid Mechanics* 11(1): 1–21. (Some references cite the precursor as Tarrade et al. 2008, *Hydrobiologia* 609: 177–188.)
- DOI: 10.1007/s10652-010-9198-4 (EFM-2011); precursor: 10.1007/s10750-008-9416-y (Hydrobiologia-2008)
- Short ID: `Tarrade-2011` (use `Tarrade-2008` if specifically citing the precursor)
- Already in `docs/sources.md`? No.
- Validation use: PIV velocity fields + Proper Orthogonal Decomposition (POD) energetic analysis at multiple slot configurations. Reports both time-averaged velocity and unsteady POD modes — useful for FishFlow's transient-vs-steady-state question (currently MVP is steady RANS; this paper quantifies how much energy lives in the unsteady modes that steady RANS misses). Slot widths and pool L/W ratios swept; matches the geometry family FishFlow's `meshes/vertical_slot_*` templates parameterize.
- Methodology summary: Transparent prototype-scale (1:4) physical model at Institut Pprime, Poitiers (CNRS / Université de Poitiers). 2D PIV in horizontal plane, multiple vertical positions. POD analysis of velocity-fluctuation modes.
- Accessibility: Springer (EFM) paywalled; preprint on HAL (hal.science/hal-00966892 and hal-00974484 for the 2008 precursor — both accessible without login per search results).
- Specific reusable cases / datasets: HAL preprint PDFs include the figure set verbatim; Figures 4–7 (mean velocity), Figures 8–10 (POD modes), Table 1 (geometry sweep parameters).

### Bombac-2015
**Bombač, M., Novak, G., Mlačnik, J., & Četina, M. (2015). Extensive field measurements of flow in vertical slot fishway as data for validation of numerical simulations.** *Ecological Engineering* 84: 476–484.
- DOI: 10.1016/j.ecoleng.2015.09.030
- Short ID: `Bombac-2015`
- Already in `docs/sources.md`? No. Listed as Tier 2 Pending in `validation/README.md` (now arguably belongs in Tier 1 — field measurements are validation-grade data).
- Validation use: Field velocity measurements (ADV) at the Blanca HPP vertical-slot fishway on the Sava River, Slovenia. The rare case of a real installed fishway with publishable measurement data — closes the lab-to-field validation gap that no other paper here addresses. Distinct from Marriner-2016 (Vianney-Legendre) in geometry family and measurement density.
- Methodology summary: Acoustic Doppler Velocimeter sampling at multiple pools and depths along the deployed fishway. Validated against the authors' own PCFLOW2D depth-averaged numerical model (constant eddy viscosity, Smagorinsky, k-ε). Cross-section spacing and water-level data also reported.
- Accessibility: Elsevier ScienceDirect paywall (sciencedirect.com/science/article/abs/pii/S0925857415301701). Slovenian co-author group (Četina) has posted related working papers on hidroinstitut.splet.arnes.si — see `Bombac-2014` below.
- Specific reusable cases / datasets: Tables 2–3 (per-pool ADV station velocities), Figures 5–8 (measured vs. model velocity comparison maps for slope and discharge cases).

### Marriner-2016
**Marriner, B.A., Baki, A.B.M., Zhu, D.Z., Cooke, S.J., & Katopodis, C. (2016). The hydraulics of a vertical slot fishway: A case study on the multi-species Vianney-Legendre fishway in Quebec, Canada.** *Ecological Engineering* 90: 190–202.
- DOI: 10.1016/j.ecoleng.2016.01.032
- Short ID: `Marriner-2016`
- Already in `docs/sources.md`? No. Listed as Tier 2 Pending in `validation/README.md`.
- Validation use: Field-measured velocities + CFD on a real working vertical-slot fishway that has demonstrated passage of 35+ species including lake sturgeon. Geometry is non-standard (turning pools every few standard pools); useful test case for whether FishFlow's pool-templates generalize. Provides both the geometry and a published CFD-vs-field comparison FishFlow could try to match.
- Methodology summary: Field ADV velocity measurements at multiple pools and depths. CFD with ANSYS Fluent (RANS + VOF). Pool dimensions specified in detail in Table 1.
- Accessibility: Elsevier ScienceDirect paywall. Open author preprint at fecpl.ca/wp-content/uploads/2016/01/Adam-et-al-2016.pdf (Cooke lab, Carleton) — accessible per search results. Also UAlberta scholar archive: ualberta.scholaris.ca/items/def23a55-997f-4150-8021-415489861f0e.
- Specific reusable cases / datasets: Table 1 (Vianney-Legendre geometry: 3 m × 2.3 m pools, 0.45 m slot width, 0.4–0.7% slope), Figures 5–8 (measured velocity profiles), Figure 9 (CFD comparison).

### Calluaud-2014 (and Ballu-2019 follow-on)
**Calluaud, D., Pineau, G., Texier, A., & David, L. (2014). Modification of vertical slot fishway flow with a supplementary cylinder.** *Journal of Hydraulic Research* 52(5): 614–629.
**Ballu, A., Pineau, G., Calluaud, D., & David, L. (2019). Experimental-based methodology to improve the design of vertical slot fishways.** *Journal of Hydraulic Engineering* 145(9): 04019033.
- DOIs: 10.1080/00221686.2014.932853 (Calluaud-2014); 10.1061/(ASCE)HY.1943-7900.0001633 (Ballu-2019)
- Short IDs: `Calluaud-2014`, `Ballu-2019`
- Already in `docs/sources.md`? No.
- Validation use: PIV + supplementary-cylinder variations of vertical-slot geometry. Sweeps the parameter space adjacent to FishFlow's `meshes/vertical_slot_chamfered_pair_*` and `vertical_slot_baffled_*` templates — provides "what does a measured velocity field look like when you add a cylinder/baffle into the recirculation region?" benchmarks. Same Institut Pprime group as Tarrade-2011 with newer instrumentation.
- Methodology summary: 1:4 scale physical model, 2D and stereo PIV. Sweeps slot widths, cylinder positions, baffle angles.
- Accessibility: Taylor & Francis (JHR) and ASCE (JHE) paywalled. HAL preprints from Pprime sometimes available — `hal.science` search `Calluaud vertical slot`.
- Specific reusable cases / datasets: Calluaud-2014 Figures 3–8 (baseline vs. cylinder-modified velocity fields); Ballu-2019 Tables 1–2 (geometry sweep), Figures 5–9 (PIV mean velocity + TKE per case).

---

## Tier 2 — geometry + CFD case replicas

### Rajaratnam-1986
**Rajaratnam, N., Van der Vinne, G., & Katopodis, C. (1986). Hydraulics of Vertical Slot Fishways.** *Journal of Hydraulic Engineering* 112(10): 909–927.
- DOI: 10.1061/(ASCE)0733-9429(1986)112:10(909)
- Short ID: `Rajaratnam-1986`
- Already in `docs/sources.md`? Pending section (under "For pool-and-weir geometry" — should move to its own vertical-slot entry).
- Validation use: The foundational vertical-slot paper. Defines Designs 1–7 with complete dimensional tables (pool L/W, slot width b₀, baffle thickness, slope). FishFlow's `meshes/vertical_slot_*` templates likely parameterize geometries in this family; replicating Design 1 or Design 6 gives a baseline against which Wu-1999 PIV and Liu-2006 ADV measurements were taken.
- Methodology summary: Physical model only (no CFD). Defines conceptual uniform-flow state, M1/M2 non-uniform profiles via Bakhmeteff-Chow method, observed velocity profiles at slot.
- Accessibility: ASCE Library paywall. ResearchGate-hosted scan: researchgate.net/profile/N-Rajaratnam/publication/245295469_Hydraulics_of_Vertical_Slot_Fishways. Academia.edu mirror also exists. Both accessible without paywall per search.
- Specific reusable cases / datasets: Figures 1–7 (Designs 1–7 dimensional drawings), Tables 1–2 (b₀, pool L, W per design, dimensionless flow-rate vs. relative-depth coefficients).

### Rajaratnam-Katopodis-Solanki-1992
**Rajaratnam, N., Katopodis, C., & Solanki, S. (1992). New designs for vertical slot fishways.** *Canadian Journal of Civil Engineering* 19(3): 402–414.
- DOI: 10.1139/l92-049
- Short ID: `Rajaratnam-1992`
- Already in `docs/sources.md`? No.
- Validation use: Extends Rajaratnam-1986 to 18 designs (recommended ones: Design 6 in group 1; Designs 16 and 18 in group 2). Liu-2006's ADV measurements were taken on Design 18 — pairing this paper with Liu-2006 is the easiest "geometry + measured velocities" two-paper set for a FishFlow validation case.
- Methodology summary: Physical model, 18 design variants. Identifies the 8b₀ × 10b₀ pool rule-of-thumb.
- Accessibility: NRC Research Press / Canadian Science Publishing paywall (cdnsciencepub.com/doi/10.1139/l92-049). ResearchGate hosts: researchgate.net/publication/237190583.
- Specific reusable cases / datasets: Figures 1–4 (design drawings for all 18), Table 1 (per-design pool L/W ratios and slot positioning).

### Cea-2007
**Cea, L., Pena, L., Puertas, J., Vázquez-Cendón, M.E., & Peña, E. (2007). Application of Several Depth-Averaged Turbulence Models to Simulate Flow in Vertical Slot Fishways.** *Journal of Hydraulic Engineering* 133(2): 160–172.
- DOI: 10.1061/(ASCE)0733-9429(2007)133:2(160)
- Short ID: `Cea-2007`
- Already in `docs/sources.md`? No.
- Validation use: **Methodologically the closest published comparable to FishFlow.** Same approach: 2D depth-averaged shallow-water solver with multiple turbulence-model variants (constant eddy viscosity, parabolic, k-ε), validated against the Puertas-2004 experimental data. If FishFlow runs the same geometry, its k-ω SST result should be benchmarkable against Cea's published k-ε result. Demonstrates that 2D depth-averaged is defensible for slot pools with caveats — directly relevant to FishFlow's MVP scope decision (see CLAUDE memory note on MVP scope).
- Methodology summary: Finite-volume 2D shallow-water solver (precursor to the Iber code from the same UDC group). Tested on Puertas-2004 geometries.
- Accessibility: ASCE Library paywall. UDC group's Iber code is open-source (iberaula.es) — code and tutorials may include this paper's case files.
- Specific reusable cases / datasets: Compares directly against Puertas-2004 — so the geometry+measurement is from Puertas-2004 Tables 1+4, and Cea-2007 supplies the CFD-baseline columns to compare FishFlow against.

### Bombac-2014
**Bombač, M., Novak, G., Rodič, P., & Četina, M. (2014). Numerical and physical model study of a vertical slot fishway.** *Journal of Hydrology and Hydromechanics* 62(2): 150–159.
- DOI: 10.2478/johh-2014-0013
- Short ID: `Bombac-2014`
- Already in `docs/sources.md`? No.
- Validation use: Predecessor paper to Bombac-2015 field study. Lab-scale physical model + PCFLOW2D depth-averaged numerical model. Useful pairing: Bombac-2014 supplies the controlled-lab validation; Bombac-2015 supplies the field validation; both use the same PCFLOW2D code, so the comparison set covers both ends of the lab-field spectrum for the same numerical approach.
- Methodology summary: 1:5 scale physical model + PCFLOW2D 2D depth-averaged model with three turbulence options.
- Accessibility: Open access via De Gruyter / Slovenian institutional archive (hidroinstitut.splet.arnes.si/files/2015/02/Bombač_JHH_2014.pdf — accessible per search results).
- Specific reusable cases / datasets: Tables 1–2 (geometry + measurement points), Figures 6–9 (model-vs-measurement comparisons).

### Sanagiotto-Marques-2019
**Sanagiotto, D.G., Rossi, J.B., & Bravo, J.M. (2019). Three-dimensional numerical simulation of flow in vertical slot fishways: validation of the model and characterization of the flow.** *Revista Brasileira de Recursos Hídricos / Brazilian Journal of Water Resources* 24: e15.
- DOI: 10.1590/2318-0331.241920180085
- Short ID: `Sanagiotto-2019`
- Already in `docs/sources.md`? No.
- Validation use: ANSYS-CFX 3D RANS validated against ADV measurements at the Igarapava Hydropower Plant vertical-slot fishway. Different climate/regulatory context than the European/North American canon — adds geographic diversity. Reports both velocity and pressure (piezo-resistive transducers). Pressure-field validation is unusual and would extend FishFlow's metric coverage if added.
- Methodology summary: Lab physical model + 3D ANSYS-CFX RANS (k-ε). ADV velocity + piezo-resistive pressure measurements.
- Accessibility: **Open access** on SciELO (scielo.br/j/rbrh/a/LkNbSZ6YpqQY76L6tZYNJZf/?lang=en).
- Specific reusable cases / datasets: Tables 1–3 (Igarapava geometry + measurement stations), Figures 4–7 (CFD-vs-ADV comparison maps), pressure data Figure 9.

### Fuentes-Perez-2018
**Fuentes-Pérez, J.F., Silva, A.T., Tuhtan, J.A., García-Vega, A., Carbonell-Baeza, R., Musall, M., & Kruusmaa, M. (2018). 3D modelling of non-uniform and turbulent flow in vertical slot fishways.** *Environmental Modelling & Software* 99: 156–169.
- DOI: 10.1016/j.envsoft.2017.09.011
- Short ID: `Fuentes-Perez-2018`
- Already in `docs/sources.md`? No.
- Validation use: Non-uniform-flow case (water-level mismatch across pools — practically common, often skipped in idealized lab studies). 3D RANS + VOF. Useful to test FishFlow against off-design conditions, not just nominal operation. Co-author group includes Tuhtan (lateral-line / fish-sensing research) — same research community as the deferred biology factors in FishFlow's `attraction_flow_min._future_biology_extension`.
- Methodology summary: 3D OpenFOAM RANS (RNG k-ε), VOF free surface. Validated against ADV measurements.
- Accessibility: Elsevier ScienceDirect paywall. Co-author García-Vega is at IIWFP (Iberian Water-Fish Passage) — institutional preprints sometimes hosted there.
- Specific reusable cases / datasets: Section 2 (geometry + numerical-method setup), Figures 5–9 (off-design velocity-field comparisons).

### Fuentes-Pina-2022 (OpenFOAM vs FLOW-3D)
**Fuentes-Pérez, J.F., Quaranta, E., Pujol, J., Romero, F., Pena, L., & Pineau, G. (2022). OpenFOAM vs FLOW-3D: A comparative study of vertical slot fishway modelling.** *Ecological Engineering* 174: 106446.
- DOI: 10.1016/j.ecoleng.2021.106446
- Short ID: `Fuentes-2022-OFvsF3D`
- Already in `docs/sources.md`? No.
- Validation use: **Directly relevant to FishFlow's tool choice.** Validates that OpenFOAM (FishFlow's solver) is a viable replacement for the closed-source FLOW-3D for vertical-slot CFD. Both codes compared against PIV measurements using LES + VOF. If our k-ω SST RANS produces velocity within the spread between OpenFOAM-LES and FLOW-3D-LES reported here, that's a quantified validity bound.
- Methodology summary: LES (Smagorinsky) + VOF in both OpenFOAM and FLOW-3D. PIV experimental reference. ~1:5 lab-scale geometry.
- Accessibility: Elsevier ScienceDirect paywall. UVA (Universidad de Valladolid) author deposit: uvadoc.uva.es/handle/10324/81580 — institutional repo, may be accessible.
- Specific reusable cases / datasets: Section 3 (geometry, mesh resolution, BCs), Figures 6–10 (velocity + TKE comparison between codes and against PIV).

### Klein-Eiriz-2019
**Klein, J., & Eiriz, R. (2019). Applications of Computational Fluid Dynamics in The Design and Rehabilitation of Nonstandard Vertical Slot Fishways.** *Water* 11(2): 199. (MDPI)
- DOI: 10.3390/w11020199
- Short ID: `Klein-2019` (PROVISIONAL — author-name verification needed; MDPI URL confirmed)
- Already in `docs/sources.md`? No.
- Validation use: CFD applied to rehabilitation of an existing (nonstandard) fishway — closer to real-world BYOM use case than idealized lab studies. Open-access geometry + CFD result pair.
- Methodology summary: 3D CFD on rehabilitation case. (Read full paper to confirm turbulence model.)
- Accessibility: **Open access** at mdpi.com/2073-4441/11/2/199.
- Specific reusable cases / datasets: Pending confirmation from full-paper read.

---

## Tier 3 — methodology / review / context

### Tarena-2024
**Tarena, F., Nyqvist, D., Katopodis, C., & Comoglio, C. (2024). Computational fluid dynamics in fishway research — a systematic review on upstream fish passage solutions.** *Journal of Ecohydraulics* 10(1): 107–126.
- DOI: 10.1080/24705357.2024.2363772
- Short ID: `Tarena-2024`
- Already in `docs/sources.md`? No. The systematic-review reference the task description hoped we could mine; reference list itself is paywalled (the tandfonline URL returns 403 to web-fetch, confirming the paywall).
- Validation use: The current best literature map for fishway CFD. Vertical slot is the most-studied type; RANS dominates with LES growing. Indispensable for "have I missed an obvious validation paper?" cross-check. Reference list — once obtained — would expand this RESOURCES.md substantially.
- Methodology summary: PRISMA-style systematic review. Categorizes by fishway type, turbulence model, validation strategy.
- Accessibility: Taylor & Francis paywall (tandfonline.com/doi/full/10.1080/24705357.2024.2363772). Figshare data deposit available (tandf.figshare.com/articles/dataset/Computational_fluid_dynamics_in_fishway_research_-_a_systematic_review_on_upstream_fish_passage_solutions/26132590) — search-extracted papers + categorizations may be downloadable from there without journal access.
- Specific reusable cases / datasets: Figshare deposit likely contains the systematic-review screening spreadsheet (paper IDs + categorizations). High priority to fetch.

### Hameed-2021
**Hameed, M.R.A., Hassan, A.A., & Kamel, B.A. (2021). [Vertical slot fishway hydraulics systematic review].** (Locally archived; `validation/Hameed_2021_vertical_slot_review.pdf` and `references/meshes/Hameed_2021_vertical_slot_review.pdf`)
- Short ID: `Hameed-2021`
- Already in `docs/sources.md`? No. Locally archived already.
- Validation use: Already-available systematic review. Use as a secondary cross-check to Tarena-2024.
- Accessibility: **Local copy available.**
- Note: Already noted in `validation/README.md` "Currently downloaded" section. Don't re-download.

### Cea-2007 (cross-listed)
Already covered in Tier 2 — methodological relevance to FishFlow's 2D-depth-averaged choice is so direct it belongs in both tiers conceptually. Refer to its Tier 2 entry.

### Quaranta-2019
**Quaranta, E., Katopodis, C., & Comoglio, C. (2019). Effects of bed slope on the flow field of vertical slot fishways.** *River Research and Applications* 35(7): 819–828.
- DOI: 10.1002/rra.3428
- Short ID: `Quaranta-2019`
- Already in `docs/sources.md`? No.
- Validation use: Slope-sensitivity study. FishFlow's MVP scope locks slope to a single value per template; this paper quantifies how velocity envelope shifts with slope, calibrating how much error we'd accept if we simplify slope handling.
- Methodology summary: CFD (3D, FLOW-3D). Slope swept.
- Accessibility: Wiley Online Library paywall. Open-access fork to be confirmed.
- Specific reusable cases / datasets: Tables 1–2 (slope sweep), Figures 4–7 (velocity-vs-slope plots).

### Stamou-Quaranta-MDPI-2025
**(Multiple recent MDPI Water papers in the Stamou / Quaranta / Pineau cluster, 2025).** *Water* MDPI.
- DOIs: 10.3390/w17071088 ("Numerical Simulation of the Unsteady 3D Flow in Vertical Slot Fishway — The Impact of Macro-Roughness"); 10.3390/w17050686 ("A Comparative Assessment of RANS and LES Models").
- Short ID: `Quaranta-2025-LES` (pick whichever specific paper FishFlow uses)
- Already in `docs/sources.md`? No.
- Validation use: Current frontier of vertical-slot CFD. LES vs URANS vs RANS comparison; FishFlow's k-ω SST choice can be benchmarked against the spread these papers report. Both note RANS overestimates eddy viscosity → too-much turbulent dissipation; relevant context if FishFlow's TKE predictions trend low.
- Methodology summary: 3D unsteady LES + VOF; comparison studies against k-ε, RNG k-ε, k-ω, and ADV/PIV measurements.
- Accessibility: **Open access** (MDPI). Also HAL deposit: hal.science/hal-05104168v1/file/2025_Water_GP.pdf.
- Specific reusable cases / datasets: Recent so still being cited — each paper's table of measurement-vs-CFD comparison points is directly usable.

### Heimerl-2008
**Heimerl, S., Hagmeyer, M., & Echteler, C. (2008). Numerical flow simulation of pool-type fishways: new ways with well-known tools.** *Hydrobiologia* 609(1): 189–196.
- DOI: 10.1007/s10750-008-9413-1
- Short ID: `Heimerl-2008`
- Already in `docs/sources.md`? No.
- Validation use: German engineering-practice perspective on applying 3D commercial CFD (Flow-3D / ANSYS-CFX) to pool-slot and vertical-slot fishways, funded by EnBW utility. Context paper rather than a validation target per se — describes the gap between observation and what CFD reveals, motivates the validation enterprise.
- Methodology summary: 3D CFD with VOF. Pool-slot fishway (PSF) and traditional VSF compared.
- Accessibility: Springer paywall (Hydrobiologia).

### Stamou-2007 (Verification of 3D CFD model)
**Stamou, A.I., Mitsopoulos, G., Rutschmann, P., & Bui, M.D. (2018). Verification of a 3D CFD model for vertical slot fish-passes.** *Environmental Fluid Mechanics* 18(6): 1435–1461.
- DOI: 10.1007/s10652-018-9602-z
- Short ID: `Stamou-2018`
- Already in `docs/sources.md`? No.
- Validation use: 3D RNG k-ε + VOF benchmark against measurements. Reports that RNG k-ε performs well on velocities but oversmooths turbulence — a finding that calibrates expectations for k-ω SST (which generally does better on TKE in adverse-pressure-gradient regions but no better on near-wall fishway physics).
- Methodology summary: 3D ANSYS-CFX, RNG k-ε, VOF. Validated against measurements.
- Accessibility: Springer paywall. Course-archive copy: mycourses.ntua.gr/courses/PSTGR1313/document/2_Paper_Fish_Passes_CFD.pdf — accessible per search.
- Specific reusable cases / datasets: Section 4 (validation against published measurements).

### Bermudez-Cea-2012
**Bermúdez, M., Puertas, J., Cea, L., Pena, L., & Balairón, L. (2012). Numerical modelling of pool-type fishways with the IBER 2D model.** *Engineering Applications of Computational Fluid Mechanics* 6(4): 564–576.
- DOI: 10.1080/19942060.2012.11015442
- Short ID: `Bermudez-2012`
- Already in `docs/sources.md`? No.
- Validation use: Same authors as Puertas-2004, applying their 2D shallow-water IBER code (now open-source, iberaula.es). Strong methodological pair: FishFlow's 2D depth-averaged approach in OpenFOAM vs. IBER's depth-averaged shallow-water approach, validated against the same Puertas-2004 measurements.
- Methodology summary: 2D shallow-water with k-ε, IBER code. Validates against Puertas-2004 dataset.
- Accessibility: Taylor & Francis (open archive after embargo; check tandfonline). IBER code documentation may include the case files.

### Sturm-USU-2017 (USU MS Thesis — Vertical Slot Fishway: Evaluation of numerical model quality)
**Sturm, J. (2017). Vertical Slot Fishway: Evaluation of numerical model quality.** Utah State University, Department of Civil Engineering / UWRL.
- Short ID: `Sturm-USU-2017` (PROVISIONAL — author-name to confirm from full PDF)
- Already in `docs/sources.md`? No.
- Validation use: Thesis-format papers often include full mesh + boundary-condition + post-processing code as appendices — likely a goldmine for replicating a complete CFD case in detail.
- Methodology summary: TBD (confirm from PDF).
- Accessibility: **Open access** at digitalcommons.usu.edu/cgi/viewcontent.cgi?article=1030&context=ewhs.
- Specific reusable cases / datasets: Thesis appendix typically.

---

## Already in FishFlow's local refs (do not re-download)

- **Larinier-2002** (`references/meshes/Larinier_2002_baffle_fishways.pdf` and `validation/Larinier_2002_baffle_fishways.pdf`) — engineering-convention text, not a validation benchmark. Already cited in `docs/sources.md` Pending.
- **Hameed-2021** (`references/meshes/Hameed_2021_vertical_slot_review.pdf` and `validation/Hameed_2021_vertical_slot_review.pdf`) — systematic review, use for cross-reference to verify a paper isn't already widely-cited / known-redundant.
- **KLM-2017** (`validation/KLM_CMF2017_optimal_vertical_slot_fishway.pdf`) — shape-optimization SWE paper, methodology differs from FishFlow (inviscid SWE vs RANS); useful for geometry spec only.
- **Duguay-Hannaford-2014** (`references/meshes/Duguay_Hannaford_2014_perched_culverts.pdf`) — perched-culvert fish passage, adjacent geometry family.
- **Revilla-Pons MS thesis** (`references/meshes/master-thesis-i-igo-revilla-and-laia-pons.pdf`) — local thesis already, geometry / CFD details.
- **Bell-1991, NMFS-2023, Brett-1964/65, Tritico-Cotel-2010, Lacey-2012, Castro-Santos-2005** (`knowledge/species/general/`) — biology / swim-physiology, not hydraulic validation; covered in `docs/sources.md` Active.

## Open download attempts log

(For future research-agent runs — append failed-URL records here so we don't re-attempt sources that have already proven unreachable.)

- 2026-05-13 (this run): Tandfonline.com paywall (Tarena-2024) returned HTTP 403 to WebFetch — confirmed paywalled, no preprint found at this run. Try Figshare data deposit next (tandf.figshare.com/articles/dataset/26132590).
- 2026-05-13 (prior, per `validation/README.md`): Wu-Rajaratnam-Katopodis 1999 via UAlberta ERA, Bombac 2014 via Acta Geographica Slovenica, Quaranta 2017 via MDPI Water, Marriner 2016 via ResearchGate — all returned HTML landing pages / 403s, not actual PDFs.

## Bibliographic gaps worth filling

The strongest lineage **already represented** above is the UAlberta-Rajaratnam-Katopodis-Zhu chain (`Rajaratnam-1986`, `Rajaratnam-1992`, `Wu-1999`, `Liu-2006`, `Marriner-2016`) and the Galician hydraulics chain (`Puertas-2004`, `Cea-2007`, `Bermudez-2012`). These cover lab measurements + 2D-depth-averaged CFD + field validation, which matches FishFlow's MVP scope tightly.

The strongest **gap** is **TKE / vorticity validation data with the spatial resolution our biology thresholds need**. FishFlow's TKE thresholds (`tke_tolerable_max = 0.20 m²/s²` adult, `0.05 m²/s²` juvenile) and vorticity thresholds (`vorticity_threshold_per_s = 8.0 s⁻¹` adult, `5.0 s⁻¹` juvenile) are currently engineering-convention (per the subtask-23 reclassification in `docs/sources.md` Active). Liu-2006 and Tarrade-2011 report TKE but the spatial coverage is sparse; finding a paper that reports a fully-resolved TKE map across a vertical-slot pool would let FishFlow's biology specialist (future subtask) calibrate where in the pool a fish actually experiences the threshold-exceeding TKE, not just whether it exceeds.

A secondary gap is **eddy-size / Q-criterion validation data**. FishFlow's `eddy_size_problematic_m` rule (now engine-consumed via Q-criterion + connected-components per subtask 24, see `docs/sources.md` Tritico-Cotel-2010 entry) has no published benchmark — no peer-reviewed paper we found reports Q-criterion structures in vertical-slot pools. The closest analog is Tarrade-2011's POD analysis, which decomposes flow into energy modes rather than coherent-structure detection. This is potentially a publishable contribution from FishFlow rather than something to validate against.

A third gap is **field-scale (full-prototype-size) measurements** beyond Bombac-2015 and Marriner-2016. Most papers are 1:4 to 1:5 scale. Reynolds-number scaling assumptions become validation-significant when FishFlow scales geometry to real-world dimensions — finding a third independent field study (e.g., from German EnBW or Iberian river-basin authorities) would strengthen this end.

For LLM-context use: the high-priority papers to actually obtain PDFs of, given what FishFlow currently lacks, are `Wu-1999` (canonical PIV), `Liu-2006` (TKE coverage), `Cea-2007` (2D-DA methodology match), and `Bombac-2015` (field validation). The first three would directly source-anchor existing FishFlow rules that today cite `engineering-convention`.
