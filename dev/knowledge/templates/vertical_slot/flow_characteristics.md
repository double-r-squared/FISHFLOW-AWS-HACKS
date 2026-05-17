# Vertical-slot ladder flow characteristics

What the LLM should expect when generating and interpreting cases for this template.

## Expected flow features

A vertical-slot fish-ladder pool has three regions a well-converged solution should resolve:

- **Jet zone**: a high-velocity stream entering through the slot (or, in the MVP rectangular simplification, through the inlet face). Velocities typically 0.5–1.5 m/s in the jet core.
- **Recirculation zones**: large eddies form in the corners of the pool downstream of the jet. These are the regions of biggest concern for fish — strong recirculation can trap juvenile fish.
- **Wake / mixing layer**: a shear layer separates the jet from the surrounding recirculating water. Most of the turbulent kinetic energy production happens here.

## Physical regime

- Reynolds number: 10⁵ to 10⁷ — fully turbulent.
- Mach number: ~0 — incompressible.
- Free-surface effects: ignored in MVP (depth-averaged 2D approximation). Will matter for accurate slot-jet behavior in v1.0.
- Gravity: not modeled (no free surface, density-uniform).
- Density: water at 15°C, ν = 1.14e-06 m²/s.

## Reasonable parameter ranges

- Inlet velocity: 0.3–1.2 m/s typical; up to 2.0 m/s for steep ladders.
- Turbulence intensity at inlet: 5–10% (jet from upstream pool).
- Turbulent length scale: ~0.1× pool length.

## Boundary condition pattern

- `inlet`: fixedValue velocity (computed from discharge / cross-section), fixedValue or turbulent intensity for k/omega, calculated for nut.
- `outlet`: zeroGradient on U, k, omega; fixedValue 0 on p (pressure outlet).
- `walls`: noSlip on U; appropriate wall functions on k, omega, nut (`kqRWallFunction`, `omegaWallFunction`, `nutkWallFunction`).
- `frontAndBack`: `empty` for 2D simulation.

## Convergence expectations

- Steady-state RANS converges in 100–500 iterations for well-conditioned cases.
- Residual targets: 1e-4 for U/p/k/omega is sufficient for screening; 1e-5 for production verdicts.
- If iterations exceed 1000 without converging, the case is likely ill-posed (mesh quality, BC mismatch, or relaxation factors too aggressive).

## Things the LLM must NOT do

- Don't use compressible solvers (rhoSimpleFoam, sonicFoam, etc.) — water is incompressible.
- Don't use multiphase solvers (interFoam, multiphaseEulerFoam) — MVP is single-phase depth-averaged.
- Don't use LES turbulence models — MVP uses RAS only.
- Don't add `g` (gravity) or `transportProperties` files — not needed for incompressible single-phase.
- Don't add `alpha.water` field — that's a multiphase field.
