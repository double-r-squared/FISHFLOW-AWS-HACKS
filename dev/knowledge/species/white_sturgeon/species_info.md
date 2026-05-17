# White Sturgeon (Acipenser transmontanus)

Largest freshwater fish in North America. PNW native (Columbia, Sacramento, Fraser basins). Kootenai River DPS ESA-listed Endangered.

## Range and population

Native to Pacific Coast rivers from Alaska to California. Major populations: Columbia River, Sacramento-San Joaquin, Fraser River, Kootenai River. Anadromous historically; many populations now landlocked behind dams.

## Life history

Long-lived (100+ years), slow-maturing (males 12-20 yr, females 25+ yr), iteroparous. Adult migrations restricted between hydropower dams in modern Columbia/Snake basin. Spawning May-July in deep, high-velocity reaches over rocky substrate.

## Body sizes

| Life stage | Total length | Notes |
|---|---|---|
| Larval / fry | <93 mm | High entrainment / impingement risk per USFWS-2024 line 1608 |
| Juvenile | 93-500 mm | Demersal already; uses deep slow-water habitats |
| Adult | 1000-3000 mm typical | Historical maximum 6 m / 600 kg (Columbia River); modern adults typically 1-3 m |

## Fish-passage characteristics — DIFFERENT FRAMEWORK FROM SALMONIDS

White Sturgeon are **demersal** (live and feed near streambed) and **do not jump** over barriers (USFWS-2024 line 1593-1596). Traditional salmonid fishways are typically unsuitable. Passage design requires different considerations:

- Minimum water depths 0.6 m (Matica 2020) / 1.0 m preferred (CDWR 2007; Webber et al. 2007)
- Velocity tolerance distance-dependent: 1.8 m/s short-distance, ~1.2 m/s for >18 m distances (USBR and CDWR 2018)
- Cannot jump; vertical drops are impassable
- Bottom-substrate continuity essential

USFWS-2024 prose explicitly notes that anadromous-salmonid-designed fishways "were not suitable for sturgeon or Pacific lamprey passage without significant retrofits" (line 397-400).

## Sources

- USFWS-2024 dedicated section (lines 1577-1620 and elsewhere)
- Matica 2020 *Considerations for Multi-Species Fish Passage in California*
- CDWR 2007 (California Department of Water Resources)
- Webber et al. 2007
- USBR and CDWR 2018
- CBWSPF 2013

## Known data gaps

- `design_max_in_slot` — **vertical-slot rule conceptually doesn't apply to sturgeon**; rule preserved for schema consistency but verdicts using it are biologically questionable
- `outlet_attraction` — sturgeon don't use attraction-jet-following the way salmonids do
- Most turbulence / shear / energy-budget rules — sturgeon biology differs fundamentally; rules would need re-derivation

## Last comprehensive refresh

**2026-05-15 (multi-species scaffold)** — initial threshold files populated from USFWS-2024 Table 1 + dedicated text section.
