# Beamish swim-mode taxonomy alignment

**Status:** deferred. Documentation polish; not load-bearing.
**Origin:** subtask 55, 2026-05-15 (re-stating subtask 54 follow-up).

## What the sources say

USFWS-2024 lines 173–181 (paraphrasing Beamish 1978):

> *"According to Beamish (1978), 'sustained' swimming extends for more
> than 200 minutes, 'prolonged' occurs for 20 seconds up to 200
> minutes, and 'burst' is up to 20 seconds. Further, Beamish (1978)
> defines 'cruising' as a subcategory of 'sustained' swimming, and
> 'critical' as a special category of 'prolonged' swimming. 'Critical'
> is the maximum velocity fish can maintain for a specified time
> (Beamish 1978)."*

USFWS-2024 + Matica-2020 (the post-subtask-54 primary chinook sources)
use the Beamish taxonomy exclusively. Bell-1991 §6 uses a different
three-mode taxonomy (cruising / sustained / darting). FishFlow's rule
names inherit Bell's labels but the biological semantics they
encode are Beamish's prolonged / sustained-equivalent.

## What FishFlow could do

Rename rules in `knowledge/species/<species>/<life_stage>/thresholds.json`
+ `fishflow/biology/verdict_engine.RULES` to align with Beamish (the
modern peer-reviewed standard):

| Current FishFlow name | Bell-1991 framing | Beamish-aligned name |
|---|---|---|
| `sustained_swim_max` | Sustained (≥ 30 s) | `prolonged_swim_max` |
| `critical_swim_speed_ucrit` | Lower-darting / U_crit | `critical_swim_speed` (unchanged; the "U_crit" suffix is Brett-1964's term) |
| `burst_swim_max` | Darting (< 30 s) | `burst_swim_max` (unchanged; already Beamish-aligned) |

The cruising sub-category isn't currently a FishFlow rule; could
remain implicit.

USFWS-2024 also documents a "long-duration sustained" (Beamish
sustained: > 200 min) chinook value = 1.04 m/s adult. Currently
unrepresented in FishFlow — would be a NEW rule under the Beamish-
aligned name `sustained_swim_max` (note: the name moves between
rules — this is why the rename + new-rule combination needs care).

Post-rename, the semantics would be:

| Beamish category | Time scale | FishFlow rule | Adult chinook value |
|---|---|---|---|
| Sustained (> 200 min) | hours | `sustained_swim_max` (new; currently absent) | 1.04 m/s |
| Prolonged (20 s – 200 min) | minutes | `prolonged_swim_max` (rename of current `sustained_swim_max`) | 3.12 m/s |
| Critical (sub-category of prolonged) | ~10 min | `critical_swim_speed` | 3.12 m/s |
| Burst (< 20 s) | seconds | `burst_swim_max` | 6.83 m/s |

## Why deferred

- **Breaks every test, knowledge file, and verdict consumer** that
  references `sustained_swim_max`. The rule name is mentioned in:
  - `fishflow/biology/verdict_engine.RULES` (the dispatcher table)
  - `knowledge/species/*/thresholds.json` (all species)
  - `knowledge/agents/biology/biology_assessment.md` (LLM prompt
    template; references rule names by string match)
  - `knowledge/agents/report/templates/default.html.j2` (report
    template)
  - 30+ tests in `tests/test_verdict_engine.py` +
    `tests/test_smoke.py` + `tests/test_recommendation_arithmetic.py`
  - Cross-species reference notes in `knowledge/species/general/`
- **Documentation polish, not biology-correctness fix**: the current
  rule semantics are correct (the value matches the Beamish
  prolonged category, which is what FishFlow intends to score); only
  the *name* is misleading. No user-facing fish-passage outcome
  changes from the rename.
- **Better done as a batch**: combine with other deferred
  documentation tasks (e.g., updating cross-species notes' Bell
  attribution to Matica primary; subtask 54 partially did this).

## When to revisit

- When the next biology drafter does a comprehensive prompt /
  threshold review and is touching many of the affected files
  anyway.
- When a new species is added (Axis A in
  `docs/future/multi_species_template_expansion.md`) and the biology
  drafter would otherwise have to author both naming conventions
  side-by-side.

## How to ship the rename safely

If / when this proceeds:

1. **Add `prolonged_swim_max` as a new key alongside `sustained_swim_max`**
   in every species `thresholds.json`. Identical value initially.
2. **Update `verdict_engine.RULES`** to dispatch BOTH names to the
   same dispatcher (transitional). New rule_kind handler accepts
   either name and folds them into one driver.
3. **Update tests + prompt template + report template to use the new
   name**. Run full suite.
4. **Drop `sustained_swim_max`** from thresholds.json + remove the
   transitional dispatch path.
5. **Add the new `sustained_swim_max`** (Beamish > 200 min, 1.04 m/s
   adult chinook) as a separate long-duration energy-budget rule
   (the "multi-pool ladder traversal" framing — supports the
   `fishway_traversal_burst_count_max` rule family).
6. **Cross-species reference notes update** to the new taxonomy.

Estimated effort: ~3 hrs (mostly mechanical sed-replace + test
fixups). Risk: low (no behavior change in step 1; backwards-compat
window in steps 2-3).

## Related future features

- `docs/future/multi_species_template_expansion.md` — every new
  species pays the rename cost; do them in a batch.
- A long-duration `sustained_swim_max` rule (Beamish > 200 min) is
  biologically meaningful for multi-pool ladders where total
  traversal time exceeds 200 min. Listed in subtask 54's "biology
  data captured that doesn't yet have rule infrastructure" as a
  candidate. The rename also unlocks naming room for that new rule
  without clashing.

## Acceptance criteria for promotion to spec

- Decision: rename now or defer indefinitely. Defer is acceptable
  per docs-polish framing.
- A trigger event (new species, new biology drafter, prompt-rewrite
  subtask) that justifies the rename's incidental cost.
