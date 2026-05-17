"""Static species/life_stage catalog for the upload_url handler.

Source: scan of dev/knowledge/species/*/{adult,juvenile}/thresholds.json
on 2026-05-16. The catalog rarely changes; this module is regenerated when
a new species lands in dev/knowledge/. Re-scan command:

    for f in dev/knowledge/species/*/*/thresholds.json; do
      python3 -c "import json,sys; d=json.load(open(sys.argv[1])); \
        print(sys.argv[1], '_scaffold_state=' + str(d.get('_scaffold_state', False)))" \
        "$f"
    done

`scaffold_state=True` means the species/life_stage's thresholds are
minimally-sourced placeholders; the verdict engine caps confidence at 0.5
for these. Users still get a verdict, just an explicitly screening-only one
(per HANDOFF.md §6).

Only chinook + steelhead are fully audited; the rest are scaffold-state.
"""
from __future__ import annotations

from typing import NamedTuple


class SpeciesEntry(NamedTuple):
    name: str
    life_stage: str
    scaffold_state: bool


SPECIES_CATALOG: tuple[SpeciesEntry, ...] = (
    SpeciesEntry("bull_trout", "adult", True),
    SpeciesEntry("bull_trout", "juvenile", True),
    SpeciesEntry("chinook", "adult", False),
    SpeciesEntry("chinook", "juvenile", False),
    SpeciesEntry("chum", "adult", True),
    SpeciesEntry("coho", "adult", True),
    SpeciesEntry("longnose_dace", "adult", True),
    SpeciesEntry("mottled_sculpin", "adult", True),
    SpeciesEntry("mountain_whitefish", "adult", True),
    SpeciesEntry("pacific_lamprey", "adult", True),
    SpeciesEntry("pacific_lamprey", "juvenile", True),
    SpeciesEntry("pink", "adult", True),
    SpeciesEntry("redside_shiner", "adult", True),
    SpeciesEntry("riffle_sculpin", "adult", True),
    SpeciesEntry("sockeye", "adult", True),
    SpeciesEntry("speckled_dace", "adult", True),
    SpeciesEntry("steelhead", "adult", False),
    SpeciesEntry("warner_sucker", "adult", True),
    SpeciesEntry("white_sturgeon", "adult", True),
    SpeciesEntry("white_sturgeon", "juvenile", True),
)

# Index for O(1) lookup. Frozen at import time.
_INDEX: dict[tuple[str, str], SpeciesEntry] = {
    (e.name, e.life_stage): e for e in SPECIES_CATALOG
}


def is_supported(species: str, life_stage: str) -> bool:
    return (species, life_stage) in _INDEX


def lookup(species: str, life_stage: str) -> SpeciesEntry | None:
    return _INDEX.get((species, life_stage))


def supported_combinations() -> tuple[SpeciesEntry, ...]:
    return SPECIES_CATALOG
