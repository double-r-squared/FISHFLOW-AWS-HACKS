# Validation references

Peer-reviewed literature for cross-checking FishFlow's CFD outputs (velocities, turbulence, vorticity, pocket / jet detection) against measured or independently-simulated values for vertical-slot fishways.

Distinct from `references/meshes/` (engineering / mesh-authoring references) and `knowledge/species/general/` (biology / swim-physiology references). This folder is specifically for **validation benchmarks** — cases we could replicate to verify FishFlow produces hydraulic-metric values consistent with the literature.

## Currently downloaded

**Note for the fork: the PDF files themselves are NOT shipped in this distribution** to keep the download lean. The table below documents what WOULD be at each path; acquire from the parent repo (`/home/nate/FishFlow/validation/` in the originating workspace), from the project's mirror at `github.com/double-r-squared/SpeciesData` per project convention, or from the original publishers. Drop the files into this directory before invoking validation-study subtasks.

| File | Why it's here | Direct validation use? |
|---|---|---|
| `KLM_CMF2017_optimal_vertical_slot_fishway.pdf` | Kadiri, Louaked, Mechkour 2017 CFM conference paper — open version of the 2025 journal article on shape-optimization of 10-pool vertical-slot ladders. SWE (shallow-water) methodology + adjoint shape optimization. | Methodology comparison only. SWE is inviscid; FishFlow is RANS. Useful for the geometry spec (0.97 × 1.213 m pools, 0.061 m baffles) but velocities won't directly compare across methodology. |
| `Hameed_2021_vertical_slot_review.pdf` | Systematic review of vertical-slot fishway hydraulics across multiple CFD studies. | Identifies which papers ARE good validation references; survey-style cross-reference. |
| `Larinier_2002_baffle_fishways.pdf` | Foundational engineering text on baffle / pool fishways. Hydraulic-design conventions (slot velocities, pool dimensions, slope ranges, drop heights). | Threshold-value validation. Several FishFlow rules anchor on Larinier-class engineering convention. |

## Pending — to be added when openly available or shared

Tier 1 (highest-value validation references):
- **Rajaratnam, Van der Vinne, Katopodis 1986** — *Hydraulics of Vertical Slot Fishways*, J. Hydraulic Eng. 112(10):909–927. Canonical paper; dimensional tables for Designs 1–7. Paywalled at ASCE.
- **Wu, Rajaratnam, Katopodis 1999** — *Structure of Flow in Vertical Slot Fishway*, J. Hydraulic Eng. 125(4):351–360. PIV velocity-field measurements. **The strongest single validation target** — actual measured velocity fields we could compare CFD against. Paywalled.
- **Puertas, Pena, Teijeiro 2004** — J. Hydraulic Eng. 130(1):10–23. Second PIV dataset. Paywalled.

Tier 2 (good but secondary):
- **Marriner, Smith, Cooke, Katopodis 2016** — Vianney-Legendre fishway hydraulics, Ecol. Eng. 90:190–202. Real-world geometry + field velocity measurements. Possibly available via author preprint.
- **Bombac, Novak, Mlacnik, Cetina 2014/15/17 series** — Multiple 2D/3D CFD papers with detailed geometry tables. Slovenian-language conference + Acta Geographica Slovenica (open access for some).
- **The user's own reference paper** — *"Numerical investigation of fishway hydrodynamics using the renormalization group turbulence model and Darcy–Forchheimer flow resistance"*. Methodology has porous-media baffle treatment which is structurally different from FishFlow's snap-resolved baffles. User to upload PDF when available.

Tier 3 (methodology-adjacent, supplementary):
- **Bates 2000** — Vertical-slot CFD validation, often-cited.
- **Quaranta et al.** various — MDPI Water (open access). Vertical-slot and Denil comparisons.

## How to use this folder

When proposing a validation subtask, cross-reference against these papers' reported values. Example structure:

> "Run FishFlow on the Rajaratnam-1986 Design 1 geometry (3 m × 1.5 m × 1 m pools, 0.3 m slot width, 5% slope), Q matched to their reported design discharge, compare extracted slot-region velocity p95 to their reported value of 2.1 m/s ± 5%."

If a paper supplies both geometry AND measured velocities (Tier 1 PIV studies), it's a strong validation target. If it supplies geometry only (most others), it's a geometric-replicate target — useful to confirm BYOM produces a viable mesh, less useful for absolute-value validation.

## Open download attempts (2026-05-13)

Tried but failed (HTML landing pages / 403 errors, not actual PDFs):
- Wu-Rajaratnam-Katopodis 1999 via UAlberta ERA
- Bombac 2014 via Acta Geographica Slovenica
- Quaranta 2017 via MDPI Water
- Marriner 2016 via ResearchGate

Most academic-publisher papers require institutional access. For Tier 1 sources, the practical path is:
- Email authors directly for preprints (effective for academic / open-source projects)
- Use institutional access if available
- Some authors post preprints on personal websites or arXiv

## Cross-reference to `docs/sources.md`

When a validation paper proves useful (i.e., we actually run a verification against it and the comparison is meaningful), register it in `docs/sources.md` as an Active source. The threshold registry can cite it via the short ID convention (e.g., `Rajaratnam-1986`, `Wu-1999`).
