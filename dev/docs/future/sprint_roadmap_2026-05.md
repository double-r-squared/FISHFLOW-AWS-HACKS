# Sprint roadmap — late-May 2026

**Sprint goal:** Build the chamber-descriptor + categorization surface needed to define meaningful design parameters, then validate the round-trip recovery pattern on `sketch-2.stl` as the canonical near-optimum baseline.

**Baseline geometry:** `meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl` — currently NOT_FISH_FRIENDLY by −11% on `outlet_attraction`; all other 7 rules pass. One small parameter adjustment (Q+12% per recommendation engine, or geometric tweak) should flip it.

**Gating priority (Nate 2026-05-14):** subtask 50 (threshold source audit) lands BEFORE any data-categorizing work. Every verdict on top of dubious thresholds is suspect — we need our numbers rock-solid before downstream work (44-47) builds on them. Subtask 48 (report layout polish) is independent and can fire in parallel with 50.

## Landed this week (committed)

| # | Subtask | What |
|---|---|---|
| 39 | BYOM cells-per-m knob | 40/80/100 mesh density tunable |
| 41 | Jet-stream attraction p95 | Replaced patch-mean V scoring; per-band diagnostic |
| 42 | Cleanup bundle | Orphan removal, regex tightening, recommendation-engine wording split |
| 43 | Shared stream detector | Outlet rule now reads the same jet detector as the render plates; report gains entrance-jet subsection |
| — | Paid-test marker | `@pytest.mark.paid` + `--run-paid` opt-in (no more accidental LLM spend on `pytest tests/`) |
| — | sketch-2 paid validation | Baseline confirmed: near-passing geometry |

## Gating audit (fires first; everything downstream waits on this)

| # | Subtask | What | Gates |
|---|---|---|---|
| 50 | Adult chinook threshold source audit | Validate every driver's cited source; `_provisional: true` flag the engineering-convention rules (`tke_tolerable_max`, `vorticity_threshold_per_s`); generalize the asterisk firing in `verdict_engine` so every rule_kind honors the flag. Does NOT change threshold values — flags only. | 44, 45, 46, 47 |

## Independent polish (can fire in parallel with 50)

| # | Subtask | What |
|---|---|---|
| 48 | Report layout: reasoning under limitations | Move "Case generation reasoning" to follow "Limitations" so they land on the same page; relocate compute-cost line to after References. Pure Jinja template edit. |

## Post-audit — data categorizing arc (drafted, awaiting 50 to land)

| # | Subtask | What | Depends on |
|---|---|---|---|
| 44 | Chamber descriptors per pool | `PoolDescriptor` + `SymmetryReport` + `FeatureAdjacency` dataclasses on `CaseMetrics`; per-pool aggregation with chamber-wide aggregate; y-axis symmetry test; pocket↔jet adjacency pairs | 50 |
| 45 | Chamber-type categorizer | Larinier-2002 / NMFS-2023 literature-anchored taxonomy → `ChamberCategory` (label + rubric + confidence); deterministic engine in `fishflow/metrics/categorizer.py` | 44, 50 |
| 46 | Parameterization / perturbation infrastructure | Expose `slot_width`, `baffle_thickness`, `wall_location`, `slope`, `structure_width` as tunable knobs; harness to regenerate the BYOM case from a perturbed parameter vector | 44, 45, 50 |
| 47 | Round-trip validation harness | Perturb sketch-2's near-optimum by one parameter, fire the pipeline, measure recovery distance. Convergence test for any future optimizer | 46, 50 |

## Out-of-sprint (parallel / deferred)

- **Subtask 40 PRE-DRAFT** — validator role. Blocked on Nate's Tier 1 paper pick (Wu-1999 PIV / Cea-2007 / Liu-2006).
- **Width-factor source review** — `docs/sources.md` Pending entry; slow async biology-specialist work.
- **Multi-band asymmetry rule** — subtask 41 follow-up; opportunistic.
- **Outlet upper-bound velocity check** — subtask 41 follow-up; opportunistic.
- **GA / optimizer MVP** — Phase 2; needs 44-47 to land first.
- **3D verification of top-K candidates** — Phase 3; future-arch in `docs/future/tiered_fidelity_optimization.md`.

## Open scope decisions before firing

### Subtask 45 — categorizer depth

- Shallow: `vertical_slot` vs `other` (binary; quick to author, less optimizer signal)
- **Medium (recommended)**: `vertical_slot` with subtypes `{centerline_jet | offset_jet} × {symmetric | asymmetric}` (4 leaves; gives the optimizer meaningful target categories)
- Deep: medium plus `pool_and_weir`, `denil_fishway`, `custom_chamber` (literature-complete but most categories never instantiate on BYOM input)

### Subtask 46 — parameter set

- **Nate's stated list** (recommended): `slot_width`, `baffle_thickness`, `wall_location`, `slope`, `structure_width`
- Plus: `pool_count`, `water_depth` (already in `user_parameters`)? Discuss before firing.
- Defer: `chamfer_radius`, baffle shape — geometry-authoring work, separate workstream.

### Subtask 47 — round-trip convergence criterion

- **Verdict match (recommended)**: `verdict` field matches original. Most forgiving; matches what biology cares about.
- Descriptor-vector match: cosine similarity ≥ 0.9 on `ChamberDescriptors`. Stricter; tests detection consistency end-to-end.
- Bit-identical parameter recovery: optimizer returns the exact original parameter vector. Strictest; rarely achievable in practice.

## Dependency graph

```
                      ┌─→ 45 ┐
                      │      │
sketch-2 (baseline) → 44 ────┼─→ 46 → 47 → GA MVP (Phase 2)
                      │      │
                      └──────┘ (descriptors feed both)
```

## Working principles

- Each subtask spec carries: locked decisions, files-to-read with paths verified, concrete deliverables, acceptance gate (free unless explicitly paid-authorized), closing-report `_audit_note_*` location.
- Subtask 41 + 42 + 43 outer structure is LOAD-BEARING. Don't revert: metric labels, `_provisional` flags, recommendation wording, biology-prompt updates. Only inner detectors / new fields reshape.
- All chamber-type criteria in 45 cite a source ID from `docs/sources.md`. Provisional criteria carry `_provisional: true` until cited; surface in driver/category audit trail.
- sketch-2 stays the canonical baseline across all four subtasks. Other geometries become regression targets later.
