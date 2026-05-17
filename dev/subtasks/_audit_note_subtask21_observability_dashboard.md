# Audit note: subtask 21, observability dashboard

## Status

Deployed. `fishflow-dev-ops` CloudWatch dashboard is live in us-west-2.
4 widgets, all in scope per spec.

Live URL:
`https://us-west-2.console.aws.amazon.com/cloudwatch/home?region=us-west-2#dashboards:name=fishflow-dev-ops`

Composite screenshot: `dev/docs/slides/cloudwatch-dashboard.png` (1236x692 PNG).

## Widgets

| # | Widget | Source | Time window | Backfill |
| --- | --- | --- | --- | --- |
| A | Pipeline wall-clock p50 / p95 | Logs Insights, PipelineLogGroup, parses `total_seconds=X` from "pipeline complete" lines | 1 day | Yes (many runs from subtasks 16, 18, 19, 20) |
| B | Lambda 4xx / 5xx errors (router + upload_url + result) | AWS/Lambda Errors metric, stacked | 1 day | Yes (CloudWatch native, 14-day retention) |
| C | Carbon-tier dispatch (live / stub / hardcoded), pie chart | Logs Insights on Router log group, parses new `carbon_tier=X` log lines | 6 hours | NO. Instrumentation new in this subtask. Populates from next Router invocation onward. |
| D | HttpApi 4xx count (proxy for anonymous-401) | AWS/ApiGateway 4xx metric, ApiId dimension | 1 day | Yes (45 hits at 16:36 UTC from subtask 20 smoke) |

Widget C's smaller window (6h vs 1d on the others) reflects the no-backfill
constraint: the `carbon_tier=` lines are emitted by handler.py code that
landed in this subtask, so prior Router invocations carry no data for the
parser. Future Router invocations populate it; the dashboard then renders
the pie automatically.

Widget D is "proxy for anonymous-401" rather than a precise 401 count.
The HttpApi 4xx metric aggregates all 4xx (401 + 400 + 404). For the
hackathon demo, anonymous-401 is the dominant 4xx contributor (45 hits
from the smoke runs are all 401). Tightening to a precise 401 split
would require enabling HttpApi access logs + a Logs Insights query on
the access log group, which the spec marked out of scope.

## Files touched

| File | Change |
| --- | --- |
| `deploy/iac/template.yaml` | New `FishFlowDashboard` resource (AWS::CloudWatch::Dashboard), 71 lines. Includes the 4-widget JSON body with Logs Insights queries + metric refs. |
| `deploy/handlers/router/handler.py` | 3 line additions to `_resolve_carbon_block`: one `logger.info("carbon_tier=...")` line in each of the three tier branches (live, stub, hardcoded). Drives widget C's data source. |
| `dev/docs/slides/cloudwatch-dashboard.png` | 1236x692 composite PNG. Top row is server-rendered metric widgets (real data); bottom row is text placeholders with the Logs Insights query bodies for widgets A and C. |

No frontend touched. No business-logic edits. No new tests required.

## Test status

`python3 -m pytest deploy/tests/ -q` continues to pass 110 / 110. The
handler.py additions are info-level log lines with no behavioral
side effects; existing tests assert on warning messages + return
values, none of which changed.

## Deploy run

- `sam validate --lint`: valid SAM Template
- `sam build`: Build Succeeded (router rebuilt with the 3 new log lines)
- `sam deploy --no-confirm-changeset`: `Successfully created/updated stack - fishflow-dev in us-west-2`
- `aws cloudwatch get-dashboard --dashboard-name fishflow-dev-ops`: returns the dashboard

## Screenshot strategy and limitation

The PNG at `dev/docs/slides/cloudwatch-dashboard.png` is a composite
because the CloudWatch dashboard console requires interactive AWS
auth (sign-in flow with MFA), which the agent cannot perform from a
headless browser. The composite uses two channels:

1. Server-rendered metric widgets via `cloudwatch:GetMetricWidgetImage`.
   IAM-based, no console session needed. Widgets B and D are real images
   with real data.
2. Text placeholders for log widgets. The CloudWatch API does not
   render Logs Insights queries to PNG; only the live console can.
   Widgets A and C are presented as their query text plus a link to the
   live dashboard URL.

A judge who wants the full live dashboard can either open the live URL
(any AWS account with read access to fishflow-dev sees it) or the user
can capture a single-frame screenshot from the console (5 seconds: open
URL, hit cmd + shift + 4, save) and overwrite the composite.

## Cost

$0 paid spend.

- CloudWatch dashboards: free for the first 3 per account; we are well
  under that quota (this is dashboard #1).
- Logs Insights queries: $0.005 / GB scanned. Our log volume is tiny
  (a few MB / day across all 4 log groups); a 1-day query scans well
  under 100 MB, costing fractions of a cent.
- `get_metric_widget_image` API calls: free.
- AWS/Lambda + AWS/ApiGateway native metrics: included.

No paid pipeline run was required for this subtask. The carbon_tier
widget will populate when the next user-triggered pipeline runs (zero
additional spend attributable here).

## Follow-ups

- Optional: enable HttpApi access logging on the PublicApi to drive a
  precise anonymous-401 widget (replacing the 4xx proxy). Adds an
  AWS::Logs::LogGroup + an `AccessLogSettings` block on the HttpApi.
  Cheap, but out of scope for this subtask's 4-widget cap.
- Optional: replace the Logs Insights placeholder bottom-row in the
  composite PNG with a real screenshot captured from the live console.
  Same image filename, drop-in replacement.
- Optional: extend the dashboard with Fargate CPU / memory percent for
  the running tasks. Would require enabling ECS container insights
  (~$0.30 / month per cluster). Out of MVP scope; flag for v2.
