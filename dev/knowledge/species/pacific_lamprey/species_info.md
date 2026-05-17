# Pacific Lamprey (Entosphenus tridentatus)

Native PNW anadromous lamprey. Tribal cultural keystone species. USFWS Pacific Lamprey Assessment (2019) identifies passage barriers as the largest threat throughout the range.

## Range and population

Native to Pacific Coast rivers from Alaska to Baja California. Major populations in Columbia, Klamath, Sacramento basins. Significantly reduced from historical range due to passage barriers + habitat loss.

## Life history

Distinct from salmon:
- **Ammocoetes (larvae)**: burrow in sediment for ~4-8 years in natal streams; filter-feed
- **Macrophthalmia (juvenile)**: post-metamorphosis migrant; downstream migration to ocean
- **Adult**: parasitic ocean phase (1-3 years feeding on host fish); upstream spawning migration; semelparous (single spawning event then death)

## Body sizes

| Life stage | Total length | Notes |
|---|---|---|
| Larval ammocoetes | 50-150 mm | Burrow-dwelling; not relevant for upstream-passage rules |
| Juvenile / macrophthalmia | 100-150 mm | Downstream migration; per USFWS-2024 Sutphin and Hueth 2010 |
| Adult | 400-800 mm typical, max ~900 mm | Upstream-migrating spawners |

## Fish-passage characteristics — UNIQUE SWIM MODE

Pacific Lamprey use **burst-and-attach** swimming — alternating burst-swim segments + oral-suction-disk attachment to substrate / wall. Enables passage of higher-velocity reaches than free-swimming allows.

USFWS-2024 Table 2 (lamprey-specific swim modes, citing LTW 2022a):
- Critical: ~0.9 m/s (Moser and Mesa 2009 / Mesa et al. 2003b)
- Free-swimming: <1.2 m/s
- Preferred free-swimming: ≤0.6 m/s
- Burst-and-attach: <2.5-3.0 m/s

Anadromous-salmonid-designed fishways "were not suitable for sturgeon or Pacific lamprey passage without significant retrofits" (USFWS-2024 line 397-400). Lamprey-specific facilities use wedge-wire substrate (USFWS-2024 line 1138) + edge-attached structures to enable burst-and-attach passage.

Non-jumpers. Edge-followers (migrate along channel walls in high-velocity reaches).

## Sources

- USFWS-2024 dedicated section (extensive coverage; Pacific Lamprey is one of three primary focus species)
- Matica 2020 *Considerations for Multi-Species Fish Passage in California*
- Moser and Mesa 2009
- Mesa et al. 2003b
- Sutphin and Hueth 2010 (juvenile / large larval burst speeds)
- LTW 2022a (lamprey swim type / speed taxonomy in Table 2)
- USFWS Pacific Lamprey Assessment (2019)

## Known data gaps + species-unique rule kinds

**_proposed rules** (subtask multi-species, 2026-05-15) requiring biology specialist review + verdict-engine integration:
- `burst_and_attach_max`: NEW rule kind for lamprey burst-and-attach swim mode. Engine integration requires geometry-side data on attachment-substrate availability (wetted ramps, wedge-wire surfaces, vertical wall texture).
- `edge_following_required`: NEW rule kind — adult lamprey require edge-attached corridors at lamprey-passable velocities in high-velocity reaches.
- Lamprey-specific climbing rules (vertical attachment surfaces) — not yet modeled.

Most rules from chinook framework don't apply cleanly to lamprey (anguilliform body, no fork length, demersal-to-mid-column distribution, burst-and-attach mode).

## Last comprehensive refresh

**2026-05-15 (multi-species scaffold)** — initial threshold files populated from USFWS-2024 Table 1 + Table 2 + dedicated text section.
