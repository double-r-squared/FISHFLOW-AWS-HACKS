# FishFlow

> Fish-passage verdicts in 30 seconds, on AWS.

Upload a fish ladder sketch (STL) plus species, life stage, and design flow. FishFlow runs a full CFD simulation on AWS Fargate, evaluates it against published USFWS criteria, and returns a regulator-grade PDF in ~30 seconds. About $0.20 per run, idles at zero.

- **Live demo**: https://d1t9ryq7u2upo0.cloudfront.net (sign up with any email; verification code arrives instantly)
- **Sample verdict PDF**: [`dev/docs/sample-verdict.pdf`](dev/docs/sample-verdict.pdf)
- **Slides**: [`dev/docs/slides/cloud-for-good.html`](dev/docs/slides/cloud-for-good.html)

![Architecture](dev/docs/slides/architecture-cloud.png)

## Why

Hydropower runs 6% of the US grid and blocks 17 ESA-listed salmon populations from spawning. The standard fix, a fish ladder, takes a senior CFD engineer weeks. Small tribal fisheries and culvert remediation projects rarely have that budget. FishFlow collapses the loop.

## Pipeline

![Pipeline](dev/docs/slides/architecture-pipeline.png)

Six steps, two AI calls (translate and assess, both Sonnet 4.5 via Bedrock in `us-west-2`). A deterministic verdict engine checks $\text{EDF} \leq 200~\text{W/m}^3$, peak velocity $v_{\max} \leq 2.4~\text{m/s}$, and other USFWS criteria; the LLM narrates the result in regulator language and cannot override pass/fail.

## Architecture

- **Always on**: CloudFront → API Gateway (HttpApi v2 with Cognito JWT) → Lambda (`upload_url`, `result`, `router`) → S3. Scales to zero.
- **Transient**: ECS Fargate runs an OpenFOAM container from ECR for ~90 s, writes outputs to S3, disappears.
- **AI**: AWS Bedrock, Sonnet 4.5. **Auth**: Cognito User Pool, self-signup. **Carbon**: ElectricityMap with a three-tier live / regional-stub / hardcoded fallback.
- **Knowledge corpus**: NMFS, USFWS, Matica, Bell composed into the assess prompt as version-controlled markdown. No managed RAG.

## Deploy

```bash
# Backend stack (Cognito + HttpApi + Lambdas + S3 + Fargate task definition)
cd deploy/iac && sam build && sam deploy --guided

# Frontend (after the stack is up so .env.production.local can be populated)
cd ../../frontend && npm install && npm run build
aws s3 sync dist/ s3://<FrontendBucketName>/ --delete --region us-west-2
aws cloudfront create-invalidation --distribution-id <FrontendDistributionId> --paths "/*"
```

The Fargate pipeline container is built in `dev/container/`; ECR push flow is documented in [`dev/subtasks/06_ecr_push_and_fargate_smoke.md`](dev/subtasks/06_ecr_push_and_fargate_smoke.md).

## Tests

```bash
python3 -m pytest deploy/tests/ -q          # 110 passing (handlers + IaC parse tests)
cd frontend && npm test                      # 45 passing (Vitest)
```

Plus paid end-to-end smokes covered in `dev/subtasks/_audit_note_subtask19_*.md` (Bedrock) and `_audit_note_subtask20_*.md` (Cognito).

## Observability

A `fishflow-dev-ops` CloudWatch dashboard ships in the SAM template (pipeline duration p50 / p95, Lambda errors, HttpApi 4xx, carbon-tier dispatch). Screenshot at [`dev/docs/slides/cloudwatch-dashboard.png`](dev/docs/slides/cloudwatch-dashboard.png).

## Layout

- `frontend/` React + TypeScript + Vite + Tailwind. Cognito sign-up / log-in flow via direct `fetch` against the Cognito IDP, no SDK.
- `deploy/` SAM template, Lambda handlers, smoke scripts, integration tests.
- `dev/` Pipeline code, prompts, knowledge corpus, subtask specs + audit notes, slide deck.

## Acknowledgements

Regulatory and biological criteria from primary sources: NMFS 2023, USFWS Region 1 2024, Matica 2020, Bell 1991. My mom is a USACE civil engineer working on hydroelectric and fish-passage projects; the corpus came off her shelf.

## License

[MIT](LICENSE)
