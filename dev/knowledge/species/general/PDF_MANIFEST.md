# Removed PDFs — manifest + acquisition pointers

The fork ships **without** the biology/physiology reference PDFs to keep the download lean (~175 MB of PDFs vs ~3 MB of code+docs). The agents need these references to do serious biology drafting work. Acquire them from one of the sources below before invoking the BIOLOGY DRAFTING role on substantive research tasks.

## What was here

| File | Size | Citation | Why FishFlow cites it |
|---|---:|---|---|
| `Bell_1991_Fisheries_handbook_of_engineering_requirements_and.pdf` | 21 MB | Bell, M.C. (1991). *Fisheries Handbook of Engineering Requirements and Biological Criteria.* USACE | Foundational engineering text. §6 Exhibit A is the chinook swim performance table (corroborating source post the 2026-05-15 "most recent source" policy). §31 (Culverts) cites vena contracta cc=0.9. §34 (Fishway Entrances) "adequate cross-section" framing for attraction flow. |
| `anadromous-salmonid-passage-design.pdf` (NMFS-2023) | 14 MB | NOAA Marine Fisheries (2023). *West Coast Region Anadromous Salmonid Passage Design Manual.* | Federal regulatory primary. §5.2.2.5 chinook entrance velocity 2.4–3.0 m/s. §5.2.2.6 chinook minimum slot width 1.25 ft. §5.5.3.3 pool dimensions. §5.5.3.1 hydraulic drop. Hydraulic-design-focused; defers to Bell-1991 for swim performance. |
| `fws-r1-fish-passage-guidelines-final-9-25-24_0.pdf` (USFWS-2024) | 1.7 MB | US Fish & Wildlife Service Region 1 (Sept 2024). *Passage Guidelines for Select Native Fishes of the Pacific Northwest.* | Federal regulatory; Table 1 is the canonical PNW swim performance + body-size compilation (cites Matica-2020). Source for the multi-species scaffold's threshold values. |
| `matica_2020_multi_species_fish_passage.pdf` | 1.1 MB | Matica, A. et al. (2020). Multi-species fish passage swim performance compilation. | Peer-reviewed compilation USFWS-2024 cites in Table 1. Primary source for the chinook sustained 3.12 / burst 6.83 / ucrit 3.12 m/s values post the 2026-05-15 biology refresh. |
| `Turbulence- Does Vorticity Affect ... Webb, P.W.; Cotel, A.J. ... Anna's Archive.pdf` | 272 KB | Webb, P.W. & Cotel, A.J. (2010). *Turbulence: Does Vorticity Affect the Structure and Shape of Body and Fin Movements?* Integrative and Comparative Biology, 50(6). DOI 10.1093/icb/icq020 | Vorticity threshold anchor. Cited the "10 s⁻¹ stability-loss reference for R=5cm eddy" used as `vorticity_threshold_per_s = 10.0`. |
| `Integrative and Comparative Biology 2010-12 Vol 50 Iss 6 ... Anna's Archive.pdf` | 106 MB | ICB Vol 50 Issue 6 (Dec 2010), full issue | Contains the Webb-Cotel-2010 paper above + related fish-biomechanics papers from the same special issue. Useful for cross-referencing the Webb-Cotel methodology. |
| `TedCastroSantosJEB2005.pdf` | 545 KB | Castro-Santos, T. (2005). *Optimal swim speeds for traversing velocity barriers.* J. Exp. Biol. 208 | Distance-maximizing swim model; non-salmonid species (American shad, alewife, etc). Background for sustained-vs-burst swim mode taxonomy. |
| `The Respiratory Metabolism and Swimming Performance of Young -- Brett, J.R. ... 1964` | 2.5 MB | Brett, J.R. (1964). *The respiratory metabolism and swimming performance of young sockeye salmon.* J. Fish. Res. Bd. Canada 21:1183–1226 | Foundational ucrit (critical swimming speed) concept. Anchor for the Brett-1964 citations in chinook thresholds. |
| `The Swimming Energetics of Salmon -- Brett, J.R. ... 1965` | 636 KB | Brett, J.R. (1965). *The swimming energetics of salmon.* Scientific American 213(2):80–85 | Body-size scaling for swim performance across salmonids. Brett-1965 body-size-scaling estimates underpin the chinook adult vs juvenile divergence. |
| `2011Lacey_etal..pdf` | 1.2 MB | Lacey, R.W.J. et al. (2011). Turbulence-fish-passage paper | Turbulence behavior reference; cited as `Lacey-2012` in some thresholds (verify date match). |
| `rstb20072082.pdf` | 1.2 MB | Royal Society Phil. Trans. B paper (verify author/year by opening) | Migration biology reference; not heavily cited in current thresholds. |
| `2284.pdf` | 901 KB | Unknown without inspection — open to identify | Lightly used; identification + re-categorization is a useful first task for whoever needs this. |

## How to acquire

Three options, in increasing effort:

1. **Parent repo (if you have access).** The original FishFlow repo at `/home/nate/FishFlow/knowledge/species/general/` has all of these in place. Copy the directory contents over the empty subset directory.

2. **`github.com/double-r-squared/SpeciesData`** (per project convention). The user mirrors the reference PDF set to a public GitHub repo. Clone that and copy the PDFs into this directory.

3. **Original sources.** Each PDF is from a published source (peer-reviewed journal, federal regulatory document, or grey literature). Acquire from the original publisher if mirroring isn't available; cite + log in `docs/sources.md`.

## What the fork CAN do without these PDFs

- Run the full pipeline (translate → mesh → solve → render → assess → report) — the verdict engine only reads `thresholds.json`, not the PDFs
- Use the pre-computed biology research artifacts in `docs/biology_research/` — those documents quote the relevant passages from the PDFs and synthesize findings; ~90% of the audit-trail context is captured there

## What the fork CANNOT do without these PDFs

- Comprehensive new biology research subtasks — the BIOLOGY DRAFTING role's "study-and-cite" pattern depends on reading source documents directly
- Acquiring the PDFs is a hard prerequisite for any subtask spec'd as "comprehensive species refresh" or "threshold-source audit"
- Promoting any of the 15 `_scaffold_state: true` species to full-rule coverage

If you fire a biology drafting subtask without first restoring the PDFs, the agent will surface a STOP-and-ask immediately. That's correct behavior — don't try to work around it.
