# Deploy Heckle (AWS, ap-southeast-2)

Everything runs in AWS account 637113187540, region **ap-southeast-2** (the organisation's policy blocks Amplify, ECS and RDS in other regions). Architecture and reasoning: [08_AWS_Migration_Plan.md](08_AWS_Migration_Plan.md).

| Piece | Service | Defined in |
|---|---|---|
| Web app + sign-in | Amplify Gen 3 app `getheckled` | `apps/web/amplify.jsonc` |
| API (+ Twilio WebSocket), dial worker, analysis worker | ECS Fargate behind ALB + CloudFront | `infra/aws` (CDK stack `Heckle`) |
| Postgres, job queue, recordings | RDS PostgreSQL 16, ElastiCache Valkey, S3 | `infra/aws` |
| LLM | Amazon Bedrock | model ids passed at deploy |

## Prerequisites

- AWS CLI v2 (recent enough to have `aws amplifygen3`), profile `heckle`.
- Docker running (CDK builds the API image locally, `linux/amd64`).
- `pnpm install` at the repo root (installs the CDK toolchain in `infra/aws`).
- CDK bootstrapped once: `cd infra/aws && pnpm exec cdk bootstrap aws://637113187540/ap-southeast-2 -c authIssuer=x -c webOrigin=x -c fastModel=x -c smartModel=x`.

## First deploy

1. **Amplify app and its auth backend.** From the repo root:

   ```sh
   export AWS_PROFILE=heckle AWS_REGION=ap-southeast-2
   aws amplifygen3 deploy --filter apps/web -e production --app getheckled --yes
   ```

   The first deploy creates the backend (sign-in users, 15-minute ES256 JWTs). `aws amplifygen3 backend info -e production` prints its URL, which is the API's `AUTH_ISSUER`.

2. **Everything else**, then the web app again with the API URL:

   ```sh
   FAST_MODEL=qwen.qwen3-235b-a22b-2507-v1:0 SMART_MODEL=deepseek.v3.2 infra/aws/scripts/deploy.sh
   ```

   The script reads `AMPLIFY_BACKEND_URL` and `AMPLIFY_APP_URL` from the live Amplify deployment, runs `cdk deploy` (VPC, RDS, Valkey, S3, secrets, ECS services, ALB, CloudFront), sets `NEXT_PUBLIC_API_URL` on the Amplify environment and redeploys the web app. The API task runs `alembic upgrade head` on start (`MIGRATE_ON_START=true`, guarded by a Postgres advisory lock).

   **Bedrock access.** This account's IAM roles are blocked from Bedrock ("Operation not allowed"), so the stack defaults to `BEDROCK_AUTH=apiKey`: put a Bedrock API key in the `heckle/bedrock-api-key` secret (`aws secretsmanager put-secret-value --secret-id heckle/bedrock-api-key --secret-string <key>`) and force a new ECS deployment. The tasks get it as `AWS_BEARER_TOKEN_BEDROCK`, which boto3 uses for Bedrock. Use `BEDROCK_AUTH=iam` in an account where the task role can call Bedrock.

3. **Smoke check** (prints at the end of the script):

   ```sh
   cd apps/api && uv run python -m heckle.tools.smoke --base-url <ApiUrl> --origin <web origin>
   ```

## Later deploys

- API or worker code: `infra/aws/scripts/deploy.sh --api-only` (CDK rebuilds and pushes the image, ECS rolls the services).
- Web code: `aws amplifygen3 deploy --filter apps/web -e production --app getheckled --yes`, or `deploy.sh --web-only`.
- Change a model: rerun the script with the new `FAST_MODEL` / `SMART_MODEL`. Model ids are never in code.

## Turning on Twilio

1. Put the real values in the `heckle/twilio` secret (keys `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_CALLER_ID`):
   `aws secretsmanager put-secret-value --secret-id heckle/twilio --secret-string file://twilio.json` (don't commit the file).
2. In the Twilio console accept the ConversationRelay AI/ML terms, enable HTTP Basic auth for recordings, and set geographic permissions. Twilio reaches the API at the CloudFront URL (`PUBLIC_BASE_URL`); ConversationRelay connects to `wss://<same host>/relay/<token>`.
3. `TELEPHONY_MODE=twilio FAST_MODEL=… SMART_MODEL=… infra/aws/scripts/deploy.sh --api-only`.

## Plans without a billing provider

Workspaces start on `BILLING_DEFAULT_PLAN` (default `free`; set `BILLING_DEFAULT_PLAN=team` on the deploy script to give everyone the full product). To upgrade one workspace, run the tool inside the API task with ECS Exec (needs the [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html)):

```sh
TASK=$(aws ecs list-tasks --cluster heckle --service-name heckle-api --query 'taskArns[0]' --output text)
aws ecs execute-command --cluster heckle --task "$TASK" --container api --interactive \
  --command "python -m heckle.tools.set_plan --workspace <id> --plan team"
```

## Operations

- Logs: CloudWatch groups `/heckle/api`, `/heckle/dial`, `/heckle/analysis`; Amplify: `aws amplifygen3 logs get -e production`.
- Secrets: `heckle/db` (RDS, generated), `heckle/api-key-pepper` (keep it: rotating it invalidates every workspace API key), `heckle/relay-token-secret`, `heckle/origin-verify` (CloudFront → ALB header), `heckle/twilio`.
- The Amplify backend on the free Basic plan pauses after 7 days without use: `aws amplifygen3 backend resume --app getheckled -e production`.
- The database has deletion protection and snapshots on stack deletion; the recordings bucket and the pepper secret are retained.

## Local development

Local dev is unchanged except for auth and the LLM:

- Postgres and Redis: `docker compose -f infra/docker-compose.yml up -d`.
- Sign-in: run the Amplify local stack from `apps/web` (`aws amplifygen3 local run --port 3901`), set `AUTH_ISSUER=http://localhost:3901` for the API and `AMPLIFY_BACKEND_URL` / `AMPLIFY_BACKEND_PUBLISHABLE_KEY=hpk_v1.local` for the web app. Or use mock mode (`NEXT_PUBLIC_USE_MOCKS=true`).
- LLM: `LLM_PROVIDER=bedrock`, `AWS_PROFILE=heckle`, `AWS_REGION=ap-southeast-2`, plus `LLM_FAST_MODEL` / `LLM_SMART_MODEL`; or `LLM_PROVIDER=fake`.
