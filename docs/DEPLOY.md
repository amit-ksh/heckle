# Deploy Heckle

The Render Blueprint builds the same Dockerfile for the API, dial worker, and analysis worker. The API also serves the ConversationRelay WebSocket. Use Neon for Postgres and Cloudflare R2 for private recordings. Deploy the web app separately.

Choose the API and web origins before creating services. The examples use `https://api.example.com` and `https://app.example.com`. Replace them with your own origins throughout. The web origin must match the browser's origin exactly, including any port and with no trailing slash.

## 1. Prepare Neon

1. Create a Neon project with PostgreSQL 16 near the Render region. The Blueprint places its services in Oregon. Create a database named `heckle`, or use the default database.
2. In **Connect**, select the target branch, database, and a role that owns the database objects. Enable connection pooling and copy the URL as `DATABASE_URL` for the API and both workers. The pooled hostname contains `-pooler`.
3. Disable connection pooling in the same dialog and copy the direct URL as `MIGRATION_DATABASE_URL` for the API. Alembic uses it during the API's pre-deploy step. Keep `sslmode=require` or a stricter mode on both URLs. Paste either `postgres://` or `postgresql://` as issued. Heckle uses asyncpg with certificate and hostname verification for Neon. Its asyncpg connection uses verified TLS when a pasted Neon URL includes a libpq `channel_binding` parameter.

## 2. Prepare Cloudflare R2

1. In **R2 Object Storage**, create a private bucket such as `heckle-recordings`. Keep public development URLs and public bucket access disabled.
2. Under **Manage R2 API Tokens**, create a token with **Object Read & Write** limited to this bucket. Save the access key ID and secret access key as `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY`.
3. Set `R2_BUCKET` to the bucket name and `R2_ENDPOINT` to the account S3 API origin shown by Cloudflare, such as `https://<account-id>.r2.cloudflarestorage.com`. Use the endpoint Cloudflare provides if your bucket uses a jurisdiction-specific endpoint.
4. In the bucket's **Settings > CORS Policy**, save the following. Include each deployed web origin users will play audio from. Heckle issues signed GET URLs for playback that expire after five minutes.

   ```json
   [
     {
       "AllowedOrigins": ["https://app.example.com"],
       "AllowedMethods": ["GET", "HEAD"],
       "AllowedHeaders": ["Range"],
       "ExposeHeaders": ["Accept-Ranges", "Content-Length", "Content-Range", "ETag"],
       "MaxAgeSeconds": 3600
     }
   ]
   ```

## 3. Prepare Clerk production

1. Create or switch to the application's **Production** instance and set up its domain. Follow the DNS verification steps shown by Clerk. Enable Organizations if the web app will use organization workspaces.
2. Copy the Frontend API URL into `CLERK_ISSUER`. It must match the `iss` claim in a production session JWT. Set `CLERK_JWKS_URL` to that issuer plus `/.well-known/jwks.json`. Set `CLERK_AUDIENCE` on all three backend services if the session JWT uses a fixed audience that Heckle should enforce.
3. Under **Webhooks**, add `https://api.example.com/webhooks/clerk`. Subscribe to `organizationMembership.created`, `organizationMembership.updated`, and `organizationMembership.deleted`. If Clerk Billing is enabled, also subscribe to `subscription.created`, `subscription.active`, `subscription.updated`, `subscriptionItem.active`, and `subscriptionItem.updated`. Copy the endpoint's `whsec_` signing secret into `CLERK_WEBHOOK_SECRET`.
4. Copy the production publishable and secret keys into `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY` on the separate web host. Set `NEXT_PUBLIC_API_URL=https://api.example.com` and `NEXT_PUBLIC_USE_MOCKS=false`. Include the web origin in the API's `CORS_ORIGINS` so Clerk session tokens from that origin pass authorized-party checks.

## 4. Prepare Twilio and Gemini

1. In Twilio, choose the account that owns a voice-capable number. Copy its Account SID and Auth Token into `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`, and use the number in E.164 format for `TWILIO_CALLER_ID`.
2. In the Twilio Voice settings, accept the ConversationRelay AI/ML terms and enable HTTP Basic authentication for recording access. Enable geographic permissions for the countries you are authorized to call. Verify the destination in Twilio if using a trial account. [Twilio setup in the API README](../apps/api/README.md#twilio-console)
3. Set `PUBLIC_BASE_URL=https://api.example.com` and `GATEWAY_PUBLIC_WSS=wss://api.example.com`. Heckle supplies `POST /twilio/answer`, `POST /twilio/status`, and `POST /twilio/recording` to Twilio per outbound call, including the workspace and call query parameters. The answer returns TwiML for `wss://api.example.com/relay/<call_token>`. This outbound flow requires only the Twilio credentials and the correct public URLs in Render.
4. Create a Gemini API key and choose available models for live turns and structured generation and judging. Set `GEMINI_API_KEY`, `LLM_FAST_MODEL`, and `LLM_SMART_MODEL` to the key and selected model IDs.

## 5. Create the Render Blueprint

1. Generate separate random values for `API_KEY_PEPPER` and `RELAY_TOKEN_SECRET` and keep the same values on all three services. Run `openssl rand -hex 32` once for each. Preserve the API key pepper across deployments to keep existing workspace keys valid.
2. In Render, choose **New > Blueprint**, connect the repository, select the branch containing `render.yaml`, and review the resources. The API uses Starter for its pre-deploy command, the two workers use Starter, and Key Value uses Starter with private access and `noeviction` for job data. Render supplies `REDIS_URL` from that instance to all three services.
3. Fill the Blueprint's environment prompts from the preceding steps. Enter identical values when a key is prompted for multiple services. Use the pooled `DATABASE_URL` everywhere and the direct `MIGRATION_DATABASE_URL` on the API. Set `PUBLIC_WEB_URL=https://app.example.com` and enter `CORS_ORIGINS` as JSON, such as `["https://app.example.com"]`. The `heckle-backend` group sets production, Twilio, and Gemini modes. The `sync: false` entries collect credentials and deployment-specific values in Render.
4. Apply the Blueprint. If using your own API hostname, add it under **Settings > Custom Domains** on the API service and follow the displayed DNS instructions. With the assigned Render hostname, confirm that the public API, gateway, frontend settings, and Clerk webhook all use that hostname before use.
5. Check the API's pre-deploy logs for `alembic upgrade head`, verify `/health/ready` is healthy, and check the logs of both workers. Run the smoke check before placing any calls.

## 6. Smoke check

From `apps/api`, run the following with the deployed API and web origins. Run it once without a token, then add `--token "$HECKLE_TOKEN"` with a fresh Clerk session JWT or an active Team workspace `hk_live_` key. You can omit `--origin` if the first entry in local `CORS_ORIGINS` matches the deployed web origin.

```sh
uv run python -m heckle.tools.smoke --base-url https://api.example.com --origin https://app.example.com
uv run python -m heckle.tools.smoke --base-url https://api.example.com --origin https://app.example.com --token "$HECKLE_TOKEN"
```

The command checks readiness, the OpenAPI document, the browser's CORS preflight, and the rejection of an unsigned Twilio status callback. With a token it also reads `GET /workspace`. It exits `0` on success, `1` if a check fails, and `2` for invalid arguments. The check places zero calls.

## Local container preflight

From the repository root, build and start the image with local Postgres, Redis, and simulated telephony. The one-shot `migrate` service completes before the API and workers start. Local recordings use a shared Docker volume.

```sh
docker compose -f infra/docker-compose.prod.yml up --build -d
docker compose -f infra/docker-compose.prod.yml ps --all
cd apps/api
uv run python -m heckle.tools.smoke --base-url http://localhost:8000 --origin http://localhost:3000
```

From the repository root, stop the stack with `docker compose -f infra/docker-compose.prod.yml down`.
