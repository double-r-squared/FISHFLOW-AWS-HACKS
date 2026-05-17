# Vertical-slot fishway schematics — URLs to check manually

**Purpose:** candidate sources for documented vertical-slot fishway geometries
(pool dimensions, slot width, baffle config, slope, discharge). Surfaced
because the automated research agent couldn't reach the web; user will
verify each URL + extract dimensions manually.

**Triage priority:** confidence in (a) URL accessibility and (b) presence
of full dimensional data. **High** = direct URL I'm confident about + paper
known to contain a geometry table or scaled figure. **Medium** = URL I'm
reconstructing from memory; ID via Google if the direct URL fails.
**Low** = general lead; search-query suggested.

## Tier 1 — High confidence, open access, dimensional data present

### Klein & Eiriz 2019 — MDPI *Water* 11(2):199
- **URL:** https://www.mdpi.com/2073-4441/11/2/199
- **DOI:** 10.3390/w11020199
- **What it has:** CFD-based rehabilitation case study of a nonstandard
  vertical-slot fishway. Should include the existing geometry + the modified
  one. Open access, full PDF downloadable.
- **What to grab:** pool dimensions, slot width, slope, target species.

### Sanagiotto, Rossi, & Bravo 2019 — *Brazilian Journal of Water Resources*
- **URL:** https://www.scielo.br/j/rbrh/a/LkNbSZ6YpqQY76L6tZYNJZf/?lang=en
- **DOI:** 10.1590/2318-0331.241920180085
- **What it has:** 3D ANSYS-CFX validation against ADV measurements at the
  Igarapava Hydropower Plant fishway (Brazil). Tables 1-3 list geometry +
  measurement stations.
- **What to grab:** Igarapava pool dimensions, slot configuration, discharge
  range, validation case parameters.

### Tarrade et al. 2011 — *Environmental Fluid Mechanics* (HAL preprint)
- **URL:** https://hal.science/hal-00966892
- **Precursor (2008):** https://hal.science/hal-00974484
- **What it has:** PIV velocity fields + POD analysis on a 1:4 lab-scale
  vertical-slot fishway. Table 1 has the geometry sweep parameters.
- **What to grab:** slot widths, pool L/W ratios, slope variations,
  discharge range. Best "lab-scale, simple plan view" candidate so far.

### Bombač et al. 2014 — *Journal of Hydrology and Hydromechanics* (open access)
- **URL primary:** https://www.sciendo.com/article/10.2478/johh-2014-0013
- **URL fallback** (institutional archive, per RESOURCES.md): hidroinstitut.splet.arnes.si/files/2015/02/Bombač_JHH_2014.pdf
- **DOI:** 10.2478/johh-2014-0013
- **What it has:** 1:5 scale physical model + PCFLOW2D numerical model.
  Tables 1-2 = geometry + measurement points; Figures 6-9 = comparisons.
- **What to grab:** the 1:5 scale lab geometry (small, simple), plus
  field-scale follow-on at Blanca HPP in Bombac-2015.

### Marriner et al. 2016 — Vianney-Legendre Fishway (open preprint)
- **URL preprint:** https://www.fecpl.ca/wp-content/uploads/2016/01/Adam-et-al-2016.pdf
- **DOI:** 10.1016/j.ecoleng.2016.01.032
- **What it has:** Real installed multi-species fishway in Quebec, Canada.
  Table 1 has full geometry: 3 m × 2.3 m pools, 0.45 m slot width,
  0.4-0.7% slope.
- **What to grab:** if you want a real-installation flavor (vs lab scale),
  this is the cleanest one. Has turning pools in the real installation —
  you'd model a straight section.

---

## Tier 2 — Federal regulatory design manuals (open, government URLs)

### NMFS-2023 — Anadromous Salmonid Passage Design Manual
- **Search:** `site:fisheries.noaa.gov "Anadromous Salmonid Passage Design Manual"`
- **Likely URL:** https://media.fisheries.noaa.gov/2023-09/Anadromous-Salmonid-Passage-Design-Manual-2023.pdf
- **What it has:** §5.5 covers vertical-slot fishway design with reference
  geometries + criteria. Slot widths, pool sizing rules, hydraulic-drop
  per pool.
- **What to grab:** the NMFS reference design (pool L = 8b₀, W = 10b₀
  rule-of-thumb where b₀ is slot width). Federally specified for chinook +
  other anadromous salmonids.

### USFWS-2024 — Region 1 Fish Passage Guidelines
- **Search:** `site:fws.gov "Passage Guidelines for Select Native Fishes"`
- **Likely URL:** https://www.fws.gov/sites/default/files/documents/fws-r1-fish-passage-guidelines-final-9-25-24.pdf
- **What it has:** Table 1 = canonical PNW species swim performance + body
  sizes. Less dimensional detail than NMFS-2023 but cross-references it.

### Rajaratnam et al. 1986/1992 — vertical-slot design papers
- **Search:** `Rajaratnam Katopodis vertical slot fishway 1992 ResearchGate`
- **Likely URL (1986):** https://www.researchgate.net/publication/245295469
- **Likely URL (1992):** https://www.researchgate.net/publication/237190583
- **What it has:** 18 design variants (1992 paper) with full dimensional
  drawings + dimensionless flow-rate coefficients. **Design 18** is the
  "recommended-for-practice" geometry — Liu-2006's ADV measurements were
  taken on it.
- **What to grab:** Design 18's geometry table. Simple plan view; well-studied.

---

## Tier 3 — Probably paywalled, mirrors may exist

### Wu, Rajaratnam, & Katopodis 1999 — *J. Hydraulic Eng.* 125(4)
- **DOI:** 10.1061/(ASCE)0733-9429(1999)125:4(351)
- **Search:** `Wu Rajaratnam Katopodis 1999 vertical slot ERA Alberta`
- **Mirror candidate:** https://era.library.ualberta.ca/ (search "Wu vertical slot")
- **What it has:** PIV on a single-slot pool, 3 slopes × 3 discharges × 4 pool widths.
  Pool 1.85 × variable × variable. Slot width 0.168 m. **The canonical
  validation case** most-replicated by later authors.

### Liu, Rajaratnam, & Zhu 2006 — *J. Hydraulic Eng.* 132(8)
- **DOI:** 10.1061/(ASCE)0733-9429(2006)132:8(765)
- **Search:** `Liu Rajaratnam Zhu 2006 vertical slot ADV ResearchGate`
- **What it has:** ADV measurements + TKE on Design 18 geometry at slopes
  5.06% and 10.52%. Geometry from Rajaratnam-1992.

### Cea et al. 2007 — *J. Hydraulic Eng.* 133(2)
- **DOI:** 10.1061/(ASCE)0733-9429(2007)133:2(160)
- **What it has:** 2D depth-averaged CFD on Puertas-2004 geometries —
  methodologically the closest published comparable to FishFlow.

### Puertas, Pena, & Teijeiro 2004 — *J. Hydraulic Eng.* 130(1)
- **DOI:** 10.1061/(ASCE)0733-9429(2004)130:1(10)
- **What it has:** Two designs (T1 single slot, T2 two slots), full
  water-depth maps across pool surface. Table 1 = geometry, Table 4 = Q vs
  water depth.

---

## Tier 4 — Search-query suggestions

For paths I'm less confident about specific URLs:

- **"Wu 1999 vertical slot fishway University of Alberta ERA"** — institutional preprint archive
- **"USACE EM 1110 fish passage"** — Engineer Manual series
- **"BC Ministry Forests fish passage design manual"** — Canadian provincial guidance
- **"Washington Department of Fish and Wildlife fishway design"** — state-level guidance
- **"Bonneville Dam fish ladder dimensions USACE Portland"** — real PNW installation
- **"NOAA fish passage GIS data"** — federal database may include built fishway dims
- **"Iber CFD vertical slot fishway tutorial"** — the Iber open-source code (iberaula.es) has tutorial case files

---

## Modeling note (for once you pick one)

The FishFlow pipeline contract from `deploy/api/contract.yaml` + `dev/examples/byom_sketch_input.json`:

- **STL:** 2D depth-averaged single-z-cell mesh of the pool geometry (with
  baffles and slots cut out). One vertical layer; you'll model the plan view
  and extrude a thin slab. Existing example
  `dev/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl` is the
  reference for shape conventions.
- **`user_parameters`** (in input.json):
  - `water_depth_m` — match the candidate's design depth
  - `discharge_cms` — match the candidate's design Q
  - `slope_pct` — match the candidate's slope (5% is a typical chinook value)
  - `biological_pool_count` — how many resting pools the geometry contains
- **Species/life_stage:** `chinook` + `adult` is the fully-audited combo
  (all other species are `scaffold_state: true`)

For the fastest CFD throughput: aim for **lab-scale** (1:4 to 1:5 typical)
with **1-3 pools** in the model — even a single-pool slice gives a usable
test case.

---

**Recommended first picks** (sorted by likely productivity):

1. **Klein & Eiriz 2019** (Tier 1, MDPI direct PDF, single CFD case)
2. **Tarrade 2011 / 2008** (Tier 1, HAL preprint, well-characterized lab geometry)
3. **Rajaratnam 1992 Design 18** (Tier 2 search; ResearchGate scan)
4. **Marriner 2016 Vianney-Legendre** (Tier 1, real-installation flavor)
5. **NMFS-2023 §5.5** (Tier 2, federal reference design — if you want
   "the standard")
