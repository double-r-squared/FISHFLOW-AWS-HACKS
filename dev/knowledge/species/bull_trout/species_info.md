# Bull Trout (Salvelinus confluentus)

Native PNW char (genus Salvelinus). ESA-listed Threatened (1999) across most of its range.

## Range and population

Native to interior and coastal river systems of the Pacific Northwest — Oregon, Washington, Idaho, western Montana, parts of BC. Multiple distinct population segments (DPS); Coastal-Puget Sound + Columbia River + Klamath + Saint Mary-Belly River DPSs.

## Life history

Three life-history forms:
- **Resident** — entire life in headwater streams; smaller body size (200-400 mm)
- **Fluvial** — migrate between river spawning grounds + downstream river mainstems (250-600 mm)
- **Adfluvial** — migrate between river spawning grounds + lakes / reservoirs (often largest, 400-700+ mm)
- **Anadromous** — rare; Coastal-Puget Sound DPS only

Spawning Sept-Nov in cold (<9°C) headwater tributaries. Juveniles rear 2-4 years in natal streams before migrating downstream.

## Body sizes

| Life stage | Total length | Notes |
|---|---|---|
| Fry / parr | 30-100 mm | Stream-resident first year |
| Juvenile | 100-250 mm | Pre-migration; USFWS-2024 surrogate guidance says juvenile chinook can substitute for juvenile Bull Trout in screening contexts |
| Adult (migratory) | 250-600 mm typical | Upstream-migrating adults per USFWS-2024 |

## Fish-passage characteristics

USFWS-2024 reports Bull Trout pass adult-salmonid-designed fishways (Lower Columbia + Lower Snake) at varying rates — Thompson Falls Dam study showed only 67% (16/24 tagged fish) full ladder ascent. Bull Trout have weaker swim capability than chinook (adult burst 2.3 vs chinook 6.83 m/s); fishway velocities tuned for chinook may be marginal for Bull Trout.

Cited jumping ability: Y, but conservative <0.5 m measured (USFWS-2024 Table 1). Anecdotal field observations of higher jumps (0.6-1.2 m) noted in USFWS-2024 prose but the conservative tabulated value is preferred for design.

## Sources

- USFWS-2024 *Passage Guidelines for Select Native Fishes of the Pacific Northwest* — Bull Trout is one of three primary species; dedicated section lines 798-998
- Mesa, Weiland, and Zydlewski 2003a (Bull Trout swim performance, USDA Forest Service San Dimas)
- Mesa et al. 2008 (cited in Table 1)
- Barrows et al. 2016 (lower Columbia / lower Snake fishway passage)

## Known data gaps (per-rule placeholders to be researched in future biology subtasks)

- `design_max_in_slot` — vertical-slot rule may not transfer cleanly; need Bull Trout-specific slot design criteria
- `outlet_attraction` — passage rules may differ from anadromous salmon (Bull Trout migration patterns are different)
- `tke_tolerable_max` — no Bull Trout-specific TKE-tolerance literature acquired; placeholder uses body-length-scaled chinook value
- `min_swimming_depth` — USFWS-2024 Table 1 cell = "No data"
- Juvenile flow depth, slot design, attraction, TKE — most rules carry placeholder values

## Last comprehensive refresh

**2026-05-15 (multi-species scaffold)** — initial threshold files populated from USFWS-2024 Table 1.
