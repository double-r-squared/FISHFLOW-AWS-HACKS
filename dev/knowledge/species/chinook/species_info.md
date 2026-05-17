# Chinook salmon (Oncorhynchus tshawytscha)

General biology shared across life stages. Per-life-stage thresholds and design guidance live in `juvenile/` and `adult/` subdirectories.

## Range and population

Native to the Pacific Rim — northern California through Alaska, also Asia (Russia, Japan). Largest of the five Pacific salmon species. Multiple distinct population segments (DPS) listed under the US Endangered Species Act, including:

- Sacramento River winter-run (Endangered)
- Sacramento River spring-run (Threatened)
- Snake River spring/summer-run (Threatened)
- Snake River fall-run (Threatened)
- Upper Columbia River spring-run (Endangered)
- Lower Columbia River (Threatened)
- Puget Sound (Threatened)

Federally listed status means fish passage facilities for affected watersheds must meet NMFS criteria — not exceed them. This raises the stakes for "screening" verdicts.

## Anadromous life cycle (relevant for fish passage)

```
Egg → Alevin → Fry → Parr → SMOLT → Ocean phase (1–6 yr) → ADULT spawning migration
                              ↑                                           ↑
                       downstream passage                         upstream passage
                       (juvenile namespace)                        (adult namespace)
```

The two passage problems are different physics and different fish:
- **Juvenile passage** — small (60-100 mm), weak swimmers, moving downstream. Concerns: avoiding entrainment in turbines/intakes, surviving through spillways, navigating around predator habitat.
- **Adult passage** — large (700-1000 mm), strong swimmers, moving upstream. Concerns: surmounting velocity barriers in fishways, finding the entrance, sustained energy budget over long migrations.

For ladder design specifically: juveniles can use adult-designed ladders going downstream (gravity helps) but the velocity/turbulence in the slot may injure them. Adults need ladders sized for their burst capabilities and energy reserves.

## Body sizes

| Life stage | Fork length | Notes |
|---|---|---|
| Fry | 30–50 mm | Just emerged; still in spawning gravel |
| Parr | 50–80 mm | Stream-resident; develops parr marks |
| Smolt | 80–150 mm | Physiological prep for saltwater; downstream migration begins |
| Adult (returning) | 700–1000 mm typical | Highly variable by population; "jacks" can be 400-600 mm |

For passage-facility analysis, the sizes that matter:
- Juvenile namespace: 60–100 mm (smolt phase, what migrates through facilities)
- Adult namespace: 700–1000 mm (returning spawners using fishways)

## Why this matters for FishFlow

A vertical-slot ladder that's "passable" for adult Chinook may be a death trap for juveniles going the other direction. Some facilities have separate juvenile bypass routes for this reason. FishFlow's verdict structure should let users assess for both — even when their immediate question is about one, the other is often the hidden constraint.

## Sources

- General biology and life-cycle reference: standard salmonid biology textbooks (Quinn 2018, *The Behavior and Ecology of Pacific Salmon and Trout*; UW Press); NOAA species pages.
- ESA listing status: NOAA Fisheries species directory (current as of 2026-05-03; status changes — re-verify before any user-facing claims).
- Fish-passage criteria are sourced per life stage in `juvenile/thresholds.json` and `adult/thresholds.json`. See `docs/sources.md` for the full bibliography.

## Last comprehensive refresh

**2026-05-15 (subtask 54)** — comprehensive chinook biology literature pass across all locally-available PDFs in `knowledge/species/general/`. Headline findings:

- **USFWS-2024 Table 1** (citing Matica 2020) added as Active source for current PNW regulatory chinook swim-performance + body-size values.
- **`min_swimming_depth` revised 0.60 → 0.37 m**, source reattributed from `engineering-convention` to USFWS-2024 / Matica 2020; `_provisional: true` flag RETIRED.
- **`jump_height_max = 2.13 m`** added as NEW `_proposed: true` entry (USFWS-2024 / Matica 2020 chinook jump capability); not yet engine-consumed (vertical-slot fishways don't require jumps; integration deferred to future biology subtask + non-vertical-slot template work).
- **DISCREPANCY surfaced** between Bell-1991 chinook sustained (2.0 m/s) and USFWS-2024/Matica-2020 chinook prolonged (3.12 m/s) — same biological category, conflicting values. Surfaced as Question for Nate in `_audit_note_subtask54.md`; no value change in this subtask.
- **USFWS-2024 corroborates** existing Bell-1991-anchored values for `burst_swim_max` (6.7 vs 6.83 m/s, within 1.9%) and `critical_swim_speed_ucrit` (3.5 vs 3.12 m/s, within 11%).

Full literature pass report: `docs/biology_research/comprehensive_chinook_survey_2026-05-15.md`.
