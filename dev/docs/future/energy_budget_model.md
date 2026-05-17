# Energy-budget passage model — forward-looking design note

**Status:** Design sketch only. Not implemented. No verdict consumes this. v1.1+ post-MVP.

Subtask 27 (Z1 of converge-and-detect) locks the per-pocket data shape that this model will eventually consume; the energy computation itself is deferred. This note exists so the next biology specialist who picks up the energy thread inherits the framing intact.

## The model

A fish enters the ladder with energy reserve `E_0` (stored glycogen / muscle ATP — Brett-1964 anchors the swim-speed-vs-fatigue curve). Each pool transit costs `E_jet` (work against the slot jet) and recovers `E_rest` (proportional to time spent in a resting pocket). The passage succeeds iff cumulative reserve never drops below the burst-fatigue floor before the fish reaches the upstream exit.

### Per-pool energy balance

```
E_n = E_{n-1}  −  E_jet,n  +  E_rest,n
```

with

- `E_jet,n` = work to traverse the slot jet of pool n
  ≈ ρ · A_fish · L_jet · V_jet² · t_traverse
  — slot jet length × velocity² × traversal time, weighted by fish's frontal area.
  Castro-Santos-2005's distance-maximizing model (`ln T = a + b · U_s`) gives
  `t_traverse(V_jet)` directly.

- `E_rest,n` = recovery in pool n's strong-resting pockets
  ≈ Σ_{p ∈ pockets in pool n} (P_recovery · t_rest(area_p, V_p))
  — recovery rate per unit time × time the fish can hold position in pocket p.
  `t_rest` scales with pocket area (room to manoeuvre) and inversely with
  V_mean (less effort to hold).

- Failure condition: `E_n − E_jet,n+1 < E_burst_floor` for any n.

### Inputs already in place after subtask 27

- `metrics.pockets` — strong-resting pockets per pool, ordered entrance→exit. Z1 lands the structure; pool-membership for each pocket comes from existing zone overlap.
- `user_parameters.pool_count` — expected count drives detected-vs-expected scoring.
- `velocity_thresholds_mps.design_max_in_pool` (= 0.30 m/s for adult chinook) — the strong-resting threshold the lasso uses.
- `velocity_thresholds_mps.sustained_swim_max` (= 2.0 m/s) — Bell-1991 anchor for E_jet penalty regions.

### Inputs needed (Z2 + later subtasks)

- **Jet-traversal cost per pool.** Z2's jet plate/feature gives `V_jet` and `L_jet` per pool. Today only the entrance jet is detected (`zones.entrance.high_velocity_jet`); a per-pool jet detection is its own subtask.
- **Species metabolic constants:**
  - `P_recovery` (J/kg/s) at sustained swim speeds — extrapolate from Brett-1964 § metabolic-rate-vs-speed curves for sockeye, scaled to chinook by body mass / temperature.
  - `E_burst_floor` (J/kg) — the energy reserve below which burst capacity collapses. Castro-Santos-2005's distance-maximizing model implicitly defines this via the lnT plateau.
  - `E_0` (J/kg) initial reserve — depends on run timing, tagging studies; treat as a population parameter with a citable range.
- **Frontal area `A_fish`** — scales with fork_length²; already have FL in `size_assumptions`. A simple `A = 0.18 × FL²` is the standard fisheries proxy.

### Why this beats the binary "valid pocket exists" verdict

Today's `design_max_in_pool` rule asks: *do biology-sized resting pockets exist whose union mean is below threshold?* This is a single yes/no per ladder. It can't tell engineers:

1. **Where exhaustion sets in.** A 6-pool ladder can pass the binary check while a fish entering at design discharge runs out of reserve at pool 4. The energy model surfaces "fails at pool 4" — that's the conversation.
2. **Pool sequencing.** Same total resting area, distributed differently across pools, produces very different success probabilities — current verdict treats them identically.
3. **Discharge sensitivity.** The current rule is sharply binary at the threshold; the energy model is continuous in V_jet, so engineers can read "this design has 20% margin at Q=0.75 m³/s, 5% margin at Q=1.0 m³/s, fails at Q=1.2".

### Sources (already in `docs/sources.md` — cite by short ID)

- **Brett-1964** — "The Respiratory Metabolism and Swimming Performance of Young Sockeye Salmon" — anchors the metabolic-rate-vs-swim-speed curves and U_crit fatigue-time definition. Page 1201 in particular gives the U_crit protocol used by every downstream salmonid energetics paper.
- **Bell-1991 §6 Exhibit A p.6.3** — chinook adult sustained / burst velocity chart; gives the species-specific scaling that this energy model needs but Brett doesn't provide directly.
- **Castro-Santos-2005** — distance-maximizing model `ln T = a + b · U_s` for migratory fish at velocity barriers. Directly gives traversal-time-vs-velocity curves we'd compose with energy reserves to compute `E_jet,n`.

All three are already locally read. No new biological literature ingestion required for the model's first version.

## Scope this note does NOT cover

- The energy computation itself (deferred — v1.1+).
- Per-pocket recovery-time function `t_rest(area, V_mean)` — needs a small biology-specialist subtask to source / derive a defensible form.
- Multi-attempt ladder traversal (a fish that drops out mid-ladder, drifts back, re-enters). Today's verdict implicitly assumes single-attempt; the energy model would need a stochastic component to address re-attempts honestly.
- Gradient-of-V along the swim path (lateral-line stimulation; Bell mentions but doesn't quantify for chinook adults).

These are explicit follow-up gaps, not bugs in the present sketch.

## When to revisit this note

- After Z2 (verdict consumes `metrics.pockets`) — the data structure will be load-bearing for the first time, and any field gaps will surface.
- When a biology-specialist subtask is queued for `P_recovery` / `E_burst_floor` sourcing — that subtask will rewrite this section's "Inputs needed" list with concrete sources + values.
- When discharge-sensitivity becomes a recurring engineer ask — that's the signal that the binary verdict is hitting its limit and energy modelling pulls its weight.
