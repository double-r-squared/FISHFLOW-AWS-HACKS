# Streaming-vs-plunging flow classifier

**Status:** deferred.
**Origin:** subtask 55, 2026-05-15.

## What the source says

NMFS-2023 §5.5.3.2.1 (lines 2718–2747) — streaming flow definition:

> *"Streaming flow – flow over a weir that falls into a receiving pool
> and where the water surface elevation of the receiving pool is above
> the weir crest elevation ... A streaming flow is an intact plume of
> water moving almost horizontal near the water surface or at the
> elevation of an orifice entrance."*

Plunging flow:

> *"Plunging flow drops vertically over an entrance sill or weir and
> then upwells downstream a few feet from an entrance. Plunging flow
> sets up a hydraulic roll where surface flow is moving in an upstream
> direction toward the entrance ... This induces fish to jump at the
> flow, which may cause injuries, and it presents hydraulic conditions
> that some species may not be able to pass or may refuse to pass
> (American shad, pink + chum salmon)."*

The transition regime between plunging and streaming is unstable and
to be avoided per Bell-1991 + Bates-1992 (large oscillations transmit
through the entire fishway).

NMFS §5.5.3.2.1 prescribes (for shad / pink / chum, where streaming is
required):

- Pink/chum: upstream weir crest submerged ≥ 0.5 ft (0.152 m) by
  downstream water surface
- American shad: upstream weir crest submerged ≥ 0.3 ft (0.091 m) by
  downstream water surface

Larinier and Travade (2002): for shad in Ice Harbor-style ladders,
head ≈ 1.3 ft with streaming flow is needed for passage.

## What FishFlow could do

Add a post-CFD chamber-category classifier label: `flow_regime ∈
{plunging, streaming, transition}`. Surfaced alongside
`chamber_category` and `chamber_subtype` (subtask 45).

Classification heuristic (post-CFD; 3D-aware):

1. **Find the weir crest / slot bottom elevation** from the STL.
2. **Find the downstream pool free-surface elevation** from the CFD
   (requires VOF / free-surface modeling, which is post-MVP) OR
   approximate from `user_parameters.water_depth_m`.
3. **Compute submergence depth Δh = water_surface − weir_crest**.
4. **Compare against the species-dependent submergence threshold**
   (pink/chum 0.152 m; shad 0.091 m; salmonids generally — either
   regime acceptable):
   - Δh < 0 → plunging (free overfall)
   - 0 ≤ Δh < (species threshold) → transition (UNSTABLE — avoid)
   - Δh ≥ (species threshold) → streaming

Alternatively, dimensionless framing: Froude number computed at the
slot / weir crest, compared against the transition value derived
from the geometry.

Schema sketch:

```jsonc
{
  "flow_regime_classifier": {
    "rule_kind": "flow_regime",
    "_diagnostic_only": true,
    "transition_unstable": true,  // mark transition as biology-unfriendly
    "species_specific_submergence": {
      "default_anadromous": 0.0,    // either regime acceptable
      "pink_chum": 0.152,           // require streaming
      "american_shad": 0.091
    },
    "source": "NMFS-2023 §5.5.3.2.1 + Bell-1991 + Bates-1992",
    "confidence": "high"
  }
}
```

## Why deferred

- **2D depth-averaged CFD can't resolve the vertical structure**
  defining streaming vs plunging. The free-surface elevation matters
  (downstream pool water surface relative to upstream weir crest);
  the 2D-collapsed model has a single representative depth.
- **Pool-and-weir / weir-and-orifice templates don't exist in MVP**:
  the rule is biologically meaningless for vertical-slot fishways
  (slot acts more like a streaming-type orifice; the regime
  distinction applies primarily to over-the-weir flows).
- **Free-surface modeling (VOF or 2-phase) is a major architectural
  change** to the solver — currently `incompressibleFluid` (single
  phase). The free-surface elevation is the key signal the classifier
  needs.

Proxy via 2D simulation:

Could a 2D-depth-averaged simulation classify the regime without
free-surface info? Plausible proxy candidates:

- **Froude number at slot/weir crest**: Fr > 1 (supercritical) often
  associated with plunging; Fr < 1 (subcritical, backwatered) with
  streaming.
- **Slot-jet velocity vs receiving-pool depth-averaged velocity
  ratio**: high ratio → jet dominates → plunging; low ratio →
  jet diffuses into receiving flow → streaming.

These are heuristic; verifying against published streaming /
plunging classification examples in Bell-1991 §32 or Clay-1995 would
strengthen the proxy.

## When to revisit

- When a pool-and-weir or weir-and-orifice template lands.
- When free-surface CFD becomes a FishFlow-supported regime
  (post-MVP).
- When a paid run on a pool-based template produces a verdict where
  the user expects the rule to fire (e.g., a chamber labeled
  fish-friendly that actually has plunging flow for a species
  requiring streaming).

## Related future features

- `docs/future/jump_height_rule_integration.md` — pool-and-weir
  templates trigger both this classifier AND the jump-height rule.
- `docs/future/multi_species_template_expansion.md` — the
  species-specific submergence thresholds (pink/chum/shad) only matter
  when those species become FishFlow-supported.

## Acceptance criteria for promotion to spec

- Decision on 2D proxy vs full-3D-with-free-surface.
- First non-vertical-slot template's `geometry_metadata.json` schema.
- Acquisition of Bell-1991 §32 or Clay-1995 for a quantitative
  proxy boundary (Froude number range, jet/pool velocity ratio).
