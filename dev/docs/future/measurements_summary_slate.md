# Future: consolidated "measurements + lassos" summary slate

**Status:** deferred. Not pressing as of 2026-05-15.
**Origin:** chat note while landing the slot-measurement annotation on the jet_compatibility plate (subtask 47 follow-up).

## Idea

Today's report has detection annotations scattered across multiple plates:

- **Pocket lassos** on the pocket_compatibility plate (per-pocket bbox + cell-cluster outline)
- **Slot measurement lines** on the jet_compatibility plate (subtask 47 follow-up — black line + perpendicular endcaps showing each STL-detected slot)
- **Stream mask** on jet_compatibility / outlet_attraction (the colored overlay region; implicit, not annotated)
- Future: vorticity-disorientation regions, attraction-band envelopes, feature-adjacency lines

Each annotation lives where its rule fires. That's fine for engineers reading the per-rule analysis but it scatters the "what did we measure?" summary across 5+ plates.

## Proposed slate

A single end-of-report **"Measurements summary"** plate that overlays *every* detected feature on a clean grey-wash field:

- All slot measurement lines (with width labels)
- All pocket bbox outlines (with index labels)
- All detected stream regions (subtle outline)
- Vorticity / TKE hot-zones if any rule fires
- Inlet + outlet patch markers

One plate, one glance, complete picture of "what FishFlow measured." Per-rule plates stay as-is for the deeper analysis.

## When to do this

When the per-plate annotation density gets visually busy enough to obscure the underlying flow field. The single slot annotation we ship today is fine on a single plate. With ~5+ overlay types per plate, the case for consolidation gets stronger.

Estimated effort: ~1.5 hrs (composite render function reusing existing helpers + report-template wiring + page-grouping update).
