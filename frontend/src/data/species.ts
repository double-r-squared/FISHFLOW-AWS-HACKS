// Static species catalog mirroring contract.yaml's SpeciesCatalog shape.
// Source of truth at runtime is GET /species (dev/knowledge/species/); this
// list is the v1 demo fallback. Update when the backend exposes the catalog.
//
// scaffold_state mirrors HANDOFF.md §6: chinook is the only fully-audited
// species; all others carry the "screening-only" caveat.

import type { SpeciesCatalog } from '../api/contract'

export const SPECIES_CATALOG: SpeciesCatalog = {
  species: [
    {
      name: 'chinook',
      life_stages: [
        { name: 'adult', scaffold_state: false },
        { name: 'juvenile', scaffold_state: false },
      ],
    },
    {
      name: 'sockeye',
      life_stages: [
        { name: 'adult', scaffold_state: true },
        { name: 'juvenile', scaffold_state: true },
      ],
    },
    {
      name: 'coho',
      life_stages: [
        { name: 'adult', scaffold_state: true },
        { name: 'juvenile', scaffold_state: true },
      ],
    },
    {
      name: 'steelhead',
      life_stages: [
        { name: 'adult', scaffold_state: true },
        { name: 'juvenile', scaffold_state: true },
      ],
    },
    {
      name: 'bull_trout',
      life_stages: [
        { name: 'adult', scaffold_state: true },
        { name: 'juvenile', scaffold_state: true },
      ],
    },
    {
      name: 'pacific_lamprey',
      life_stages: [{ name: 'adult', scaffold_state: true }],
    },
    {
      name: 'white_sturgeon',
      life_stages: [{ name: 'adult', scaffold_state: true }],
    },
  ],
}
