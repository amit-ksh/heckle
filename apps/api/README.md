# Heckle API

See [RUNNING.md](RUNNING.md) for local Postgres, Redis, and worker setup.

## Twilio Console

1. Under **Account Dashboard**, copy the Account SID and Auth Token for the account that owns the caller ID. Use live credentials for the smoke call.
2. Under **Phone Numbers > Manage > Active numbers**, select a voice-capable Twilio number. If needed, use **Phone Numbers > Manage > Buy a number** and select one with Voice capability. On a trial account, add and verify the destination under **Phone Numbers > Manage > Verified Caller IDs**. [Twilio Voice trial setup](https://www.twilio.com/docs/usage/trials/try-out-voice)
3. Under **Communications > Voice > Settings > Privacy & Security**, accept the predictive and generative AI/ML features addendum and save to enable Conversation Relay. On the same page, enable **HTTP Basic authentication for media access** and save. [Conversation Relay onboarding](https://www.twilio.com/docs/voice/conversationrelay/onboarding) · [Authentication for voice recordings](https://help.twilio.com/articles/55716443330203)
4. Under **Communications > Voice > Settings > Geo permissions**, enable the authorised destination country if it is disabled. [Voice geographic permissions](https://help.twilio.com/articles/55716436867739)

Heckle supplies the answer, status, and recording callbacks through the outbound Calls API. The signed `/twilio/answer` endpoint serves the ConversationRelay TwiML. The API requests recording from answer with both tracks on separate channels and no silence trimming. A TwiML App and inbound number webhook are unnecessary for this outbound flow. [Twilio Calls API](https://www.twilio.com/docs/voice/api/call-resource)

## Environment

Set the API, gateway, and workers to use the same database, Redis namespace, and Twilio settings. Expose the API over HTTPS and the gateway over WSS with a publicly trusted certificate. Use the external hostnames even when a reverse proxy forwards traffic internally. `PUBLIC_BASE_URL` serves `/twilio/answer`, `/twilio/status`, and `/twilio/recording`. `GATEWAY_PUBLIC_WSS` serves `/relay/{call_token}`. Both hosts must serve `/health/ready` over HTTPS for the smoke preflight.

| Key | Value |
| --- | --- |
| `TELEPHONY_MODE` | `twilio` for real calls. |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | Live account credentials. The token authenticates Twilio callbacks and recording downloads. |
| `TWILIO_CALLER_ID` | Voice-capable Twilio caller ID in E.164. |
| `TWILIO_MACHINE_DETECTION` | `Enable` by default. `DetectMessageEnd` waits for the machine greeting to finish. |
| `PUBLIC_BASE_URL`, `GATEWAY_PUBLIC_WSS` | Public `https://` and `wss://` base URLs. |
| `RELAY_TOKEN_SECRET` | Shared random secret of at least 32 bytes for relay tokens and signed local audio. |
| `TELEPHONY_PRICE_PER_MINUTE_CENTS` | Price per started minute, default `25`. `CallDuration` takes precedence over `RecordingDuration`. Voicemail is excluded from workspace credit usage. |
| `RECORDING_WAIT_SECONDS` | Seconds judging waits for audio evidence, default `45`. |
| `RECORDINGS_BUCKET`, `AWS_REGION` | Private S3 bucket for recordings and snippets (default region `ap-southeast-2`). Credentials come from the default AWS chain (ECS task role, or `AWS_PROFILE` locally). Signed playback links expire after five minutes. |
| `ENVIRONMENT`, `RECORDINGS_DIR` | With `ENVIRONMENT=dev` and no `RECORDINGS_BUCKET`, write WAVs to `RECORDINGS_DIR` (default `recordings`). The API and analysis worker need access to the same directory. |
| `LLM_PROVIDER`, `LLM_FAST_MODEL`, `LLM_SMART_MODEL` | `openai` (any provider with an OpenAI-compatible API), `bedrock` (default, credentials from the AWS chain) or `fake`. Model ids are supplied only through configuration. |
| `LLM_BASE_URL`, `LLM_API_KEY` | Address and key for the `openai` provider, for example `https://api.tokenfactory.nebius.com/v1`. To change provider, change these and the model ids. `uv run python -m heckle.tools.list_models` lists what the key can use and `uv run python -m heckle.tools.live_llm_check` tries each feature once. |
| `LLM_FAST_OPTIONS`, `LLM_SMART_OPTIONS` | Optional JSON merged into each `openai` request, for settings only some models have, for example `{"reasoning_effort": "low"}`. |
| `AUTH_ISSUER`, `AUTH_CLOCK_SKEW_SECONDS` | Amplify Gen 3 backend URL. It is the JWT issuer and audience, with signing keys at `{AUTH_ISSUER}/auth/jwks`. |
| `DATABASE_URL`, or `DB_SECRET` | `DB_SECRET` is the JSON of an RDS-generated secret and is used when `DATABASE_URL` is unset. |
| `MIGRATE_ON_START` | `true` makes `python -m heckle.tools.entrypoint api` run `alembic upgrade head` under a Postgres advisory lock before serving. |
| `TWILIO_SMOKE_WORKSPACE_ID`, `TWILIO_SMOKE_AGENT_VERSION_ID`, `TWILIO_SMOKE_SCENARIO_ID` | Workspace, agent version, and single scenario to use for a smoke call. The workspace must have attested ownership or permission for the destination. |

Apply the database migration with `uv run alembic upgrade head`, then start the API, dial worker, and analysis worker. With credentials configured, run from `apps/api`:

```sh
uv run python -m heckle.tools.twilio_smoke --to <authorised-e164-number>
```

The tool checks configuration and public readiness, then submits one ordinary run for the configured scenario. It prints the call status, measured duration, agent latency percentiles, and snippet count. Offline tests mock Twilio HTTP and generate their own dual-channel audio. The evidence worker uses `ffmpeg` and `webrtcvad` when available and supports PCM WAV and energy-based speech detection with the Python standard library.

## Call imports and retention

Apply migration `0010` with `uv run alembic upgrade head` and start the API and analysis worker. Submit a transcript to `POST /agents/{id}/imports` as JSON turns, plain text with `Agent:` and `Caller:` lines, or multipart with a `transcript` field and an optional `audio` file. WAV and MP3 uploads are limited to 25 MB. MP3 needs `ffmpeg` on both the API and worker hosts. Production audio storage uses the private S3 bucket.

`GET /imports/{id}` returns the judged call. To turn an imported failure into a regression test, call `POST /imports/{id}/scenario` with a `gauntlet_id`, then lock the finding. The import and scenario draft record LLM spend without consuming call credits.

| Setting | Default | Purpose |
| --- | --- | --- |
| `PII_REDACTION` | `regex` | Accepts `off`, `regex`, or `llm`. The model pass receives text after regex redaction. |
| `PII_KEEP_ORIGINAL` | `false` | Saves the import redaction map until retention purges it. |
| `RETENTION_FREE_DAYS` | `7` | Free plan retention in days. |
| `RETENTION_PRO_DAYS` | `30` | Pro plan retention in days. |
| `RETENTION_TEAM_DAYS` | `90` | Team plan retention in days. |

Workspace admins can set `redact_report_cards` and shorten `retention_days` with `PATCH /workspace`. Set `retention_days` to `null` to restore the plan default. The analysis worker runs retention daily. Expired report cards keep redacted receipts. Deleting a locked test releases its expired evidence at the next purge.
