# AWS migration plan

Heckle moves to one AWS account (652086271768, profile `amit-admin`) in **ap-southeast-2 (Sydney)**. The organisation's service control policy denies Amplify, ECS and RDS in every other region, so everything runs in Sydney.

Removed: Render (`render.yaml`), Neon, Cloudflare R2, Google Gemini, the direct Anthropic client, Clerk (auth, organizations, billing, webhooks) and the Vercel deployment.

## Target architecture

| Concern | Before | After |
|---|---|---|
| Web app (Next.js 15) | Vercel | **Amplify Gen 3** app `getheckled`, `production` environment, monorepo root `apps/web` |
| Sign-in | Clerk | **Amplify Gen 3 backend auth** (Better Auth, email and password). The browser gets a 15-minute ES256 JWT. |
| Workspaces, roles, invites | Clerk Organizations and webhooks | Heckle's own tables and API (`/workspaces`, `/workspace/invites`, `/invites/{token}/accept`) |
| Billing | Clerk Billing | Plan stored on the workspace (`BILLING_DEFAULT_PLAN`), pricing page without checkout |
| API and ConversationRelay WebSocket | Render web service | **ECS Fargate** service behind an ALB, fronted by **CloudFront** for HTTPS and WSS |
| Dial and analysis workers | Render workers | Two ECS Fargate services from the same image |
| Postgres | Neon | **RDS PostgreSQL 16**, `db.t4g.micro`, private subnets |
| Queue | Render Key Value | **ElastiCache (Valkey)** `cache.t4g.micro`, private subnets |
| Recordings | Cloudflare R2 | **S3** private bucket, presigned GET for playback |
| LLM | Gemini API | **Amazon Bedrock** Converse API, IAM role auth |
| Secrets | Render env | **Secrets Manager** (`heckle/app`), RDS-generated DB secret |
| Infrastructure as code | `render.yaml` | **AWS CDK (TypeScript)** in `infra/aws` |

The API verifies the Amplify JWT itself: JWKS at `<AMPLIFY_BACKEND_URL>/auth/jwks`, `alg` ES256, `iss` and `aud` both equal to the backend URL, `role` = `authenticated`. Heckle's data stays in RDS under Alembic; the Amplify backend database holds only sign-in users.

### Why not everything on Amplify

Amplify Gen 3 hosts web frameworks and its own Postgres, auth and Data API. It cannot run Heckle's Python API, the long-lived Twilio ConversationRelay WebSocket, or the arq workers, so those run on ECS. The Amplify Postgres stays dedicated to auth: Heckle's schema, migrations and service access patterns don't fit its row-level-security Data API.

### Networking

- New VPC, 2 AZs, public and isolated subnets, **no NAT gateway** (cost). Fargate tasks run in public subnets with a public IP so they reach Bedrock, Twilio, the Amplify JWKS, ECR and Secrets Manager. Their security group accepts traffic only from the ALB.
- RDS and Valkey sit in isolated subnets, reachable only from the task security group.
- The ALB accepts only CloudFront's origin-facing prefix list and requires a secret `X-Origin-Verify` header that CloudFront adds. Everything else gets 403.
- CloudFront: caching disabled, all methods, all viewer headers except Host, WebSockets supported. Its `*.cloudfront.net` URL is `PUBLIC_BASE_URL`, and `wss://` on the same host is `GATEWAY_PUBLIC_WSS`.

## Models (Bedrock, Sydney)

Claude, GPT-6, Grok and GLM-5.4 need a model agreement in this account and are not used. Measured on 15 Dec 2026 in ap-southeast-2 (on-demand, no agreement):

| Role | Setting | Model id | Why | Price per 1M tokens (in / out) |
|---|---|---|---|---|
| Live heckler turns, streamed | `LLM_FAST_MODEL` | `qwen.qwen3-235b-a22b-2507-v1:0` | ~0.9 s median time to first token, strong instruction following | $0.23 / $0.91 |
| Generation, Claim Check, verdicts | `LLM_SMART_MODEL` | `deepseek.v3.2` | Strong reasoning, correct structured verdicts via tool use | $0.64 / $1.91 |

Model ids live only in deploy configuration (CDK context), never in code. Changing a model is a redeploy.

## Work items

| Id | Lane | Summary |
|---|---|---|
| **B22** | Backend (`apps/api`) | Bedrock client, S3 storage, Amplify JWT auth, Heckle-owned workspaces and invites, Clerk/Gemini/Anthropic/R2/Neon removal, migration 0013, `MIGRATE_ON_START` |
| **F16** | Frontend (`apps/web`) | Amplify auth SDK replaces Clerk, workspace switcher and invites on the new API, static pricing, `amplify.jsonc`, Next.js on the Amplify adapter |
| **I1** | Lead (`infra/aws`, root) | CDK stack, deploy script, remove `render.yaml`, docs |
| **D1** | Lead | Deploy: Amplify `production` (gives the auth issuer), CDK stack, Amplify vars, smoke check, live E2E, then delete the Vercel project |

Specs: [B22](tasks/B22-aws-backend.md), [F16](tasks/F16-amplify-auth.md).

## Deploy order

1. `aws amplifygen3 create` + `deploy -e production` from `apps/web`. That creates the auth backend and prints `AMPLIFY_BACKEND_URL`.
2. `cdk deploy` with context `authIssuer=<AMPLIFY_BACKEND_URL>`, `webOrigin=https://<amplify domain>` and the model ids. That gives the CloudFront API URL.
3. `aws amplifygen3 var set NEXT_PUBLIC_API_URL=<cloudfront url>` and redeploy production.
4. Smoke check (`heckle.tools.smoke`), then a live sign-up → agent → run in the browser.
5. Delete the Vercel project after the Amplify site is verified.

## Cost (approximate, Sydney, per month)

Fargate (3 small tasks) ~$35, RDS t4g.micro + 20 GB ~$22, Valkey t4g.micro ~$15, ALB ~$22, public IPv4 addresses ~$15, CloudFront/S3/Secrets/Logs ~$5. Total **~$110/month**, plus Bedrock tokens and Twilio minutes. Amplify Gen 3 Basic plan is free. Its backend pauses after 7 idle days (`aws amplifygen3 backend resume`).

## Telephony

Twilio isn't set up yet, so the stack deploys with `TELEPHONY_MODE=simulated` (the built-in simulated agent; CI checks and the demo gauntlet work). Switching to Twilio is: put the three Twilio values in the `heckle/app` secret, redeploy with context `telephonyMode=twilio`.
