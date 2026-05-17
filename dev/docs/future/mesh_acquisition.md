# Mesh acquisition — where to get and how to build test meshes

Captured 2026-05-03 from research-agent survey. Not actionable until we hit a wall on synthetic test meshes; this is the lookup map for when we need real-world geometries.

## TL;DR

- **Ready-to-run OpenFOAM fishway cases probably don't exist publicly.** Plan to build meshes ourselves from published dimensions in peer-reviewed papers.
- **The MVP-priority single source is Rajaratnam et al. 1986** — the canonical vertical-slot fishway paper with full dimensional tables for Designs 1–7. Pair it with Wu/Rajaratnam/Katopodis 1999 (PIV measurements) for validation.
- **Government agencies (USACE-ERDC, USBR-TSC) have CAD on request** — email-direct works better than portal-search for educational/open-source projects.
- **University thesis archives are under-utilized goldmines** — University of Alberta (Rajaratnam lineage) likely has the most complete fishway geometry data behind no paywall.

## Categories ranked by what's actually reachable

### 1. Build ourselves from published dimensions (highest priority)

The most reliable path. Authors who have published vertical-slot fishway geometry with enough detail to reconstruct in blockMesh or snappyHexMesh:

| Source ID | What we get | Use |
|---|---|---|
| **Rajaratnam-1986** | *Hydraulics of Vertical Slot Fishways*, J. Hydraulic Eng. 112(10):909-927 — Designs 1-7 with pool/slot/baffle dimensions | MVP geometry source — Designs 1 and 6 most-cited |
| **Rajaratnam-Katopodis-Solanki-1992** | *New Designs for Vertical Slot Fishways*, Can. J. Civil Eng. 19:402-414 — additional baffle variants | Design diversity for testing |
| **Wu-1999** | *Structure of Flow in Vertical Slot Fishway*, J. Hydraulic Eng. 125(4):351-360 — PIV velocity-field measurements | **Validation target** — compare our CFD to their measured velocities |
| **Puertas-2004** | J. Hydraulic Eng. 130(1):10-23 — PIV in vertical-slot fishway | Second validation candidate |
| **Bombac-2014/15/17 series** | Multiple 2D/3D CFD papers with detailed geometry tables | Geometry + comparable CFD baselines |
| **Marriner-2016** | *Vianney-Legendre fishway hydraulics*, Ecol. Eng. 90:190-202 — real-world geometry, field validation | Real-world test case |
| **Larinier-2002** | *Pool fishways, pre-barrages and natural bypass channels*, Bull. Fr. Pêche Piscic. 364 Suppl. — pool-and-weir standards | When we add pool-and-weir template |
| **Katopodis-1997** | *Denil fishways of varying geometries*, J. Hydraulic Eng. 123(7):624-631 — Denil baffle geometry | When we add denil template |
| **Cheong-2006 + Kim/Kavvas/Anderson follow-on** | Sturgeon fishway hydraulics | When we add sturgeon species |

**Highest-leverage MVP path:** Pull Rajaratnam 1986 + Wu 1999 together — geometry plus PIV validation in one matched pair.

### 2. Direct dataset downloads (low confidence — verify availability)

Worth searching but don't expect turnkey OpenFOAM cases:

- **HydroShare** (CUAHSI) at `hydroshare.org` — better odds than Zenodo for hydraulics datasets
- **Zenodo** — search `"vertical slot fishway" CFD` or `"fish ladder" OpenFOAM`. MDPI *Water* papers (Bombac, Quaranta, Fuentes-Perez, Marriner) sometimes attach supplementary files (2018-2023 window)
- **GitHub** — search `fishway`, `fish-ladder`, `pool-weir CFD` (mostly student projects, often non-OpenFOAM)
- **OpenFOAM Wiki Showcases** — historical user-contributed cases

Verify before relying on any of these — the research agent could not confirm URLs were live or that supplementary materials were still attached.

### 3. General CFD benchmark suites — adjacent physics

Validates our solver/turbulence-model setup, not fishway-specific:

- **ERCOFTAC Classic Database** (`cfd.mace.manchester.ac.uk/ercoftac/`) — backward-facing step (Driver-Seegmiller, case 030), 2D channel with periodic hills (case 081), square-cylinder wake (case 080). Free for academic use, registration required. **Backward-facing step is the closest single-phase analog to our slot-jet recirculation.**
- **NASA Turbulence Modeling Resource** (`turbmodels.larc.nasa.gov`) — 2D backward-facing step, axisymmetric jet. Aerospace-flavored but excellent RANS validation.
- **Periodic Hill (Frohlich/Mellen/Rodi)** — standard separated-flow benchmark, meshes circulate widely.
- **Johns Hopkins Turbulence Database** (`turbulence.pha.jhu.edu`) — DNS channel flow at multiple Re, useful for sanity-checking turbulence-model setup.

### 4. OpenFOAM tutorial cases worth focusing on

Already accessible via `docker run --rm fishflow/openfoam:12 bash` then browse `/opt/openfoam12/tutorials/`:

| Tutorial case | Why it's relevant |
|---|---|
| `incompressibleFluid/pitzDaily` | Backward-facing step — closest single-phase analog to slot jet expanding into a pool. **Use as smoke-test geometry.** |
| `incompressibleFluid/cavity` (lid-driven) | Recirculation validation, low cost. Smoke test for post-processing. |
| `incompressibleFluid/bump2D` | Channel flow over a bump, near-wall behavior |
| `incompressibleVoF/weirOverflow` | **Most directly relevant** — when we add free-surface, this maps almost 1:1 to a pool-and-weir fishway pool |
| `incompressibleVoF/damBreak` | VoF baseline for free-surface convergence settings |

### 5. Government and engineering organizations — CAD on request

These have geometry; getting it requires emailing a person, not downloading from a portal.

- **USACE Engineering Research and Development Center (ERDC)**, Coastal & Hydraulics Lab (Vicksburg, MS) — Technical Reports (TR series) with full fishway hydraulic models (AdH, SRH-2D, FLOW-3D mesh descriptions). Search `erdc-library.erdc.dren.mil` for "fish passage." Public domain.
- **USBR (Bureau of Reclamation) Technical Service Center, Denver** — Hydraulic Investigations & Lab Services Group. "Hydraulic Laboratory Reports" (HL-series) for physical-model fishway studies (Red Bluff, Tracy, Klamath). **Strongest combination of geometry + measured velocity data.** Public domain dimensions; CAD on request.
- **USGS Columbia River Research Lab (Cook, WA) and Conte Anadromous Fish Research Center (Turners Falls, MA — Castro-Santos's lab)** — peer-reviewed fishway studies, data sometimes on `sciencebase.gov`.
- **NOAA NWFSC (Northwest Fisheries Science Center)** — Columbia/Snake fishway evaluation reports. Geometry described, CAD rare.
- **FERC dam relicensing dockets** (`elibrary.ferc.gov`) — Exhibit drawings include fishway plan/section dimensions. Tedious but free. Public record.
- **WDFW Fish Passage Design Manual** — standard pool-and-weir and culvert baffle dimensions. Good for parametric geometry generation.

### 6. University hydraulics labs

- **IIHR-Hydroscience & Engineering, University of Iowa** — strongest US hydraulics lab; Constantinescu's group does dam/fishway-adjacent LES. Data shared on request.
- **University of Alberta** (Rajaratnam's home institution; now Zhu, Loewen) — original vertical-slot work. **Theses on `era.library.ualberta.ca` are under-cited goldmines** — masters/PhD theses contain full geometry tables, mesh details, sometimes raw velocity data. **High-value, no paywall.**
- **University of Massachusetts Amherst — Castro-Santos / Conte Lab** — behavior-focused, geometry data limited.
- **Laval University (Lacey)** — turbulence-on-fish work; supplementary data sometimes on Borealis (Canadian Dataverse).
- **Penn State (Hotchkiss group), Utah State (UWRL), Colorado State** — culvert fish passage. UWRL has strong physical-modeling tradition.
- **Politecnico di Torino (Quaranta) and Universidade da Coruña (Pena, Cea, Puertas, Bermúdez)** — European vertical-slot CFD groups.

## Concrete recommended sequence (when we get to using real meshes)

1. **Pull OpenFOAM tutorials into local test-case storage** — `pitzDaily` and `weirOverflow` from the Docker container
2. **Digitize Rajaratnam 1986 Figure 6 (Design 1)** — build a `blockMeshDict` from it, our first real-world-derived test case
3. **Cross-validate against Wu 1999** — compare our CFD slot-jet velocity field to their measured PIV
4. **Email USACE-ERDC and USBR-TSC** with a one-paragraph project description requesting hydraulic-model CAD for fishway studies. Response rates are reasonably high for educational/open-source uses.
5. **Trawl University of Alberta thesis archive** for Rajaratnam-lineage theses with complete geometry tables
6. **Add new sources to `docs/sources.md` Active section** as we start citing them

## Promote-from-pending list (already in docs/sources.md)

When we start using these, move from Pending to Active in `docs/sources.md`:

- Rajaratnam 1986 → vertical-slot benchmark cases
- Larinier 2002 → pool-and-weir template
- Katopodis 1997 → denil template
- Cheong 2006 → sturgeon species (future life stage)
- Wu 1999, Puertas 2004 → CFD validation reference data

## Honest gaps

- **Cannot confirm any source is current/accessible** — research was done from training knowledge with web tools blocked. Every URL above needs verification before use.
- **No turnkey OpenFOAM fishway cases known to exist publicly** — every test mesh will be built by us from scratch.
- **Validation data exists in published figures, not as digital datasets** — digitizing PIV plots is a real cost we'll absorb when we want validation.
- **Whether any 2023-2025 paper now ships an OpenFOAM case as supplementary material is unknown.** Check MDPI *Water*, *Ecological Engineering*, *J. Ecohydraulics*, *Water Resources Research* once web search is available.
