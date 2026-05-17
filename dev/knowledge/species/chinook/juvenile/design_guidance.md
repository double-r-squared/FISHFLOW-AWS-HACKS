# Juvenile Chinook salmon — design guidance for the Biology agent

Context the Biology agent uses when interpreting CFD output for juvenile Chinook fish-passage assessment. Read this alongside `thresholds.json`.

## Fish in question

Juvenile Chinook salmon (Oncorhynchus tshawytscha), typical fork length 60–100 mm at the start of downstream migration (smolt stage). At this size:

- Aerobic swimming capacity is limited; sustained swimming above ~0.5 m/s exhausts them quickly.
- Burst capacity is high but only sustainable for seconds, not minutes.
- Body length is comparable to small eddies (50–150 mm) — those eddies disorient them.
- Lateral line is the primary sensory system for flow navigation; high-frequency turbulence overwhelms it.
- Skin and scales are thin; high shear strain rates cause injury before fish even feel disoriented.

## What this means for assessment

The agent's job is to look at simulation results (velocity field, TKE, vorticity, shear) and decide:

1. **Can a fish physically pass through this geometry?** (sustained velocity not too high, burst zones short)
2. **Will it choose to?** (avoidance thresholds not exceeded, no large disorienting eddies)
3. **Will it be injured if it does?** (shear injury thresholds not exceeded)

These are three different questions. A ladder can be passable but unsafe (fish gets through but is injured), or safe but not passable (fish refuses to enter), or unsafe AND not passable (no fish moves through, the ones that try are injured).

## Metrics to extract from CFD output

### Mean velocity magnitude (|U|)

- Compute peak |U| in the passage path (the hypothetical streamline a fish would follow).
- Compare to `sustained_swim_max` (0.46 m/s) — if exceeded for more than a few cm of path, fish can't sustain.
- Compare to `burst_swim_max` (2.13 m/s) — if exceeded anywhere, fish can't pass that point at all.
- Compare to `design_max_in_slot` (1.5 m/s) — engineering target, not a hard limit.

### Turbulent kinetic energy (TKE = 0.5 * (u'² + v'² + w'²))

- TKE is output directly by k-omega SST as the `k` field.
- Map regions where k > `tke_disorienting_max` (0.05 m²/s²).
- A passage path with sustained k > 0.05 is likely to disorient fish.

### Vorticity magnitude (|ω| = |∇ × U|)

- Compute from velocity field using ParaView's `Compute Derivatives` filter or numpy curl.
- Vorticity above `vorticity_threshold_per_s` (5.0 s⁻¹) impairs navigation.
- Used together with TKE — high vorticity AND high TKE together is the worst combination.

### Eddy size estimation

- Hardest metric to compute reliably. For MVP, use vorticity-based clustering: connected regions of |ω| > threshold define eddies; characteristic diameter is sqrt(area / π) for 2D.
- Future: Q-criterion or λ₂ vortex identification for cleaner eddy boundaries.
- Eddies with diameter in the `eddy_size_problematic_m` range (0.05–0.15 m) AND with TKE > disorienting threshold are the most concerning.

### Shear strain rate (|S| = sqrt(2 * S_ij * S_ij), where S_ij is the symmetric part of ∇U)

- Compute from velocity gradient.
- Map regions where |S| > `shear_strain_rate_injury` (500 s⁻¹) — injury risk.
- Map regions where |S| > `shear_strain_rate_avoidance` (200 s⁻¹) — fish will actively avoid.

## Verdict logic

The agent produces one of three verdicts using `verdict_rules` from thresholds.json:

1. **fish_friendly** — all metrics comfortably below thresholds with margin
2. **marginal** — close to thresholds or brief excursions
3. **not_fish_friendly** — sustained exceedance or trapping geometry

For each verdict, the agent must produce:

- Which specific metric(s) drove the verdict
- Where in the geometry the issue is (e.g. "downstream-left corner of pool, x=2.1m y=0.4m")
- What the operator could change to improve it (e.g. "widen slot from 0.30m to 0.40m to drop slot velocity below burst threshold")

## Confidence

Every verdict must include a confidence score 0–1 derived from:

- Mesh quality: cell count near critical regions, y+ values on walls
- Convergence depth: how close residuals got to target
- Threshold proximity: how close measured values are to threshold values
- Source confidence: average `confidence` field across thresholds that drove the verdict

If overall confidence < 0.7, the verdict is "screening only — recommend specialist review" rather than a definitive assessment. This guards against the agent overcommitting on marginal CFD.

## What NOT to do

- Don't say "safe" or "unsafe" without stating which metric was decisive and where.
- Don't extrapolate beyond the simulated regime (different species, life stages, geometries — those need different thresholds).
- Don't treat MVP single-phase, depth-averaged 2D results as definitive for free-surface effects (slot jet plunge, surface roller). Flag this limitation in marginal cases.
- Don't recommend operational changes that would require re-simulation without saying so explicitly.
