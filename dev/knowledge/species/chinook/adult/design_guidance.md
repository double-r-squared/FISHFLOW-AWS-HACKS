# Adult Chinook salmon — design guidance for the Biology agent

Context the Biology agent uses when interpreting CFD output for adult Chinook fish-passage assessment. Read alongside `thresholds.json` and `../species_info.md`.

## Fish in question

Adult Chinook salmon returning from ocean to freshwater spawning grounds. Fork length typically 700–1000 mm, weight 5–25 kg. Migration is anaerobic-capacity-limited: adults have finite glycogen reserves that deplete with each burst-swim event.

Key biology:
- Strong sustained swimmers (~2 m/s for 30+ min) but burst capacity (~6.7 m/s) only sustainable for seconds
- Lateral line tolerates higher turbulence than juveniles (larger body integrates over smaller eddies)
- Energy budget is the primary constraint on long ladders — fish that can pass each individual obstacle may still fail the ladder cumulatively
- Highly motivated swimmers when sexually mature; will attempt impossible passages, leading to injury/exhaustion if facility allows it

## What this means for assessment

The adult-passage question is fundamentally different from juveniles:

| Concern | Juvenile | Adult |
|---|---|---|
| Primary risk | Disorientation in turbulence, entrainment | Velocity barriers, exhaustion |
| Failure mode | Fish gets confused, loses passage path | Fish enters and exhausts, falls back |
| Critical metrics | TKE, eddy size near body length | Sustained velocity, burst events count, energy budget |
| Time scale | Seconds to minutes | Hours to days (entire ladder traversal) |

The agent's job is to answer:
1. **Can the adult enter the fishway?** (attraction flow at entrance ≥ minimum)
2. **Can it pass each individual obstacle?** (slot velocity ≤ burst capacity, drop ≤ max)
3. **Will it run out of energy before completion?** (cumulative burst events ≤ budget)
4. **Are pool resting zones adequate?** (mean velocity ≤ pool max, depth ≥ pool min)
5. **Will it be injured if it tries?** (shear strain rate < injury threshold)

A facility can fail any of these and still look "passable" on a single-pool analysis. The cumulative energy budget is what catches problems with long ladders that look fine pool-by-pool.

## Metrics to extract from CFD output

### Mean velocity magnitude (|U|)

For adults, three regions matter — analyze each separately:
- **Slot regions**: peak |U|. Compare to `burst_swim_max` (6.7 m/s = absolute limit) and `design_max_in_slot` (2.4 m/s = engineering target).
- **Pool regions**: mean |U|. Compare to `design_max_in_pool` (0.30 m/s, anchored to NMFS-2023 §5.9.2.3.3 resting-pool average velocity). Above this, fish must actively cruise to maintain pool position and the pool ceases to be a true resting region.
- **Entrance / attraction zone**: 95th-percentile |U| (the high-velocity slot jet adults home in on). Must be ≥ `attraction_flow_min` (2.0 m/s, anchored to Bell-1991 sustained_swim_max). Below this the entrance jet is too weak for adults to detect and lock onto.

### Sustained-velocity regions and energy budget

Identify regions where |U| is between sustained_swim_max (2.0 m/s) and Ucrit (3.5 m/s). These are "burst-required" segments. Count them per ladder traversal:
- ≤ 5 burst events: probably OK
- 5–10: marginal, fish may fatigue
- > 10: fish will exhaust, fall back, or fail to complete

This is `energy_budget.fishway_traversal_burst_count_max` in thresholds.json.

### Turbulent kinetic energy (TKE)

Adults tolerate ~4x more TKE than juveniles (`tke_tolerable_max` = 0.20 m²/s²). Map regions exceeding this; for adults the concern is fall-back risk (fish gives up and drops back), not disorientation.

### Eddy size

Adult-relevant eddy sizes are 0.4–1.0 m (matched to body length). Vorticity-based clustering same as juveniles.

### Shear strain rate

Higher tolerance than juveniles — `shear_strain_rate_injury` = 1500 s⁻¹ (vs 500 for juveniles). Map regions exceeding this; adult skin is thicker but injury is still possible at high enough shear.

### Depth and drops

Adults need substantially more water — 0.6 m minimum swimming depth, 1.5 m minimum pool depth, max 0.30 m drop per pool. These are geometric constraints — read from blockMeshDict / mesh, not from the velocity field.

## Verdict logic for adult assessment

The adult verdict has more components than juvenile because of the energy-budget dimension. The agent should produce:

1. **Per-obstacle pass/fail** for each slot, drop, and constriction in the ladder
2. **Cumulative burst-event count** for the full traversal
3. **Energy-budget verdict** based on cumulative burst events vs `fishway_traversal_burst_count_max`
4. **Overall verdict** combining per-obstacle and cumulative analyses

Use the `verdict_rules` from thresholds.json. Always specify which metric(s) drove the verdict and where in the geometry they exceeded threshold.

## Special considerations

### Fall-back behavior

If a fish enters a fishway, encounters an impassable section, and exits back out, that's fall-back. Fall-back is not just "didn't pass" — it's energy spent that can't be recovered, and fish that fall back often die from exhaustion before re-attempting. The agent should flag designs where the entrance is easy but a downstream section is impassable.

### Jacks (precocious males)

Some Chinook populations have a high proportion of "jacks" — males that return to spawn 1 year early at 400-600 mm. Their swim capacity is closer to juvenile than adult. If a population is known jack-heavy, run analysis for both adult and juvenile and report the worse verdict.

### Temperature effects

All thresholds assume ~10°C water (typical migration temperature for Pacific salmon). Above 18°C, sustained swim capacity drops 30-50%. The MVP doesn't model temperature — flag this limitation in the verdict if the user mentions a warm-water context.

## What NOT to do

- Don't treat adult passage like a single-pool problem. Energy budget over the full ladder is decisive for many failures.
- Don't apply juvenile thresholds to adults — they're 4-10x off in some categories. Always load from the right life-stage namespace.
- Don't claim "passable" for a design where one obstacle is marginal even if average is fine. The fish encounters the worst obstacle at full energy depletion.
- Don't ignore attraction flow. A "passable" fishway with no attraction flow is functionally useless.
