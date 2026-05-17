# Multi-document reports (future work)

Captured from Nate's request 2026-05-03. The current `report.pdf` bundles three audiences' content into one document. Splitting it into separate PDFs per audience, all sharing the same per-run report folder, is planned.

## Status

NOT BUILT. Current report is a single `report.pdf` at `reports/<unix_ts>-report/report.pdf`. Planned split below.

## Target structure

Per pipeline run, the `reports/<unix_ts>-report/` folder contains one folder per audience:

```
reports/1777867449-report/
  analysis.pdf        engineer-facing — verdict, design, figures, threshold table
  analysis.html       intermediate (debugging)
  cost.pdf            finance/admin-facing — LLM tokens, AWS resources, totals, models
  cost.html
  methodology.pdf     QA/auditor-facing — agent reasoning, model versions, source citations,
                      knowledge base versions, convergence behavior
  methodology.html
  metadata.json       shared run metadata (timestamps, case dir, log paths) — links to
                      logs/<step>/<iso_ts>_<step>.log files for full traceability
```

The current single `report.pdf` becomes `analysis.pdf` (rename, not restructure — the analysis content is already what's there). The two new docs are additive.

## Why three docs

- **Different audiences want different formality.** Engineering wants visualizations and recommendations. Finance wants line-item costs with model + provider breakdown. QA wants a reproducibility trail.
- **Different recipients.** A real customer routes the cost doc to procurement and the analysis doc to the project file. Bundling them means everyone gets every doc.
- **Different cadences for review.** Analysis is read once. Cost is rolled up monthly. Methodology is consulted only when something is questioned.
- **Different sensitivity.** The methodology doc could expose prompt content / model choices that we may not want shared externally; finance docs may carry contract-rate pricing.

## Cost report — content

Required sections:

1. **Summary** — total cost, run duration, depth tier chosen
2. **Per-step LLM costs**
   - Step name (translate, assess)
   - Model used (full identifier — e.g. `anthropic/claude-haiku-4.5`)
   - Provider (openrouter / anthropic-direct / etc.)
   - Input tokens, output tokens, total tokens
   - Per-token rates (from OpenRouter `/api/v1/models` at run time)
   - Cost in USD per step
3. **AWS resource costs (when cloud-deployed)**
   - Batch instance hours × instance pricing
   - Lambda invocations × duration × memory
   - S3 storage × time held
   - Step Functions state transitions
   - SES email delivery
   - Data transfer (egress)
   - Tagged with `job_id` for per-job attribution via Cost Explorer
   - Estimated at completion + flagged "actuals reconcile in ~24h via Cost Explorer API"
4. **CO2 estimate** — per the roadmap's carbon-tracking goal (`carbon_g = instance_hours × instance_power_w × grid_intensity_g_per_kwh / 1000`)
5. **Comparison to depth tier baseline** — "you chose Standard tier (~$0.20 expected); actual was $0.18"

For local-only runs (today, no AWS): show LLM costs only with a clear "AWS section will populate when cloud-deployed" placeholder. Don't show $0.00 — that's misleading.

## Methodology document — content

Required sections:

1. **Software versions** — fishflow git SHA, Python version, OpenFOAM version, PyVista version, anthropic/openai SDK versions
2. **LLM configuration** — for each agent: model identifier, temperature, max_tokens, full prompt template path + git SHA
3. **Knowledge base snapshot** — for each artifact loaded:
   - File path
   - Git SHA at run time
   - Brief content summary (e.g. "vertical_slot/geometry_metadata.json — pool 3.0×1.5×1.0m, slot 0.30m, kOmegaSST")
4. **Source citations** — full bibliographic entries from `docs/sources.md` for every source referenced by the verdict drivers
5. **Translator agent reasoning** — full text (currently buried in the analysis report's appendix)
6. **Convergence trace** — final residuals per equation, iteration count, time-step
7. **Validation result** — blockMesh + foamRun pass/fail, any warnings
8. **Reproducibility checksum** — hash of (input JSON + knowledge base SHAs + model identifier) so a third party can verify reproducibility

## Implementation plan (when we get to building this)

1. Refactor `fishflow/report/builder.py` to support multiple templates (one per doc type)
2. Three Jinja2 templates under `knowledge/agents/report/templates/`:
   - `analysis.html.j2` (rename current `default.html.j2`)
   - `cost.html.j2`
   - `methodology.html.j2`
3. `ReportBuilder.build_all()` produces all three PDFs into the per-run folder
4. `scripts/run_report.py` adds a `--docs analysis,cost,methodology` flag (default: all three)
5. Pipeline run summary mentions all generated docs by path
6. Smoke test verifies all three PDFs are produced

## Cloud cost tracking — implementation

Pre-requisite: AWS deployment exists (Phase 2/3 work).

1. Tag every AWS resource (Batch jobs, Lambda functions) with `fishflow:job_id={timestamp}` so Cost Explorer can attribute spend
2. Save per-step start/end timestamps + resource consumption to the structured run JSON
3. Add a `cost_estimator.py` module that converts resource consumption to estimated dollars using static pricing tables (instance hourly rate, S3 $/GB-month)
4. After Cost Explorer reconciles (~24h), optionally re-fetch actuals via the AWS Cost Explorer API and update the cost report

## Why deferred

For solo development today, three audiences don't exist yet. Building this now is overhead with no consumer. Build when:
- A real beta user requests audience-separated reports, OR
- We're building the UI (Phase 3) and want each doc downloadable separately, OR
- Cloud deployment is in place and AWS costs are real (then the cost doc has actual content)

The current single `report.pdf` is a good placeholder — it has the analysis content and shows LLM cost at the bottom. Adequate for MVP screening.
