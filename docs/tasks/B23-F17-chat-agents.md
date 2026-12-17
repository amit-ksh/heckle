# B23 + F17: test text chatbots as well as voice agents

Today an agent is a phone number. After this task an agent has a **channel**: `voice` (as now) or `chat`, a text chatbot behind an HTTPS endpoint. The same hecklers, gauntlets, judge, receipts, locked tests, CI gate and report cards work for both. A chat run types messages instead of placing a call, so it needs no phone number, Twilio account or call credits.

Voice behaviour must not change. Every existing test keeps passing without weakening it.

## Contract (both lanes build to this)

`Agent`:

| Field | Type | Notes |
|---|---|---|
| `channel` | `"voice" \| "chat"` | Always present. Existing agents are `voice`. |
| `phone_number` | `string \| null` | `null` for chat agents. |
| `chat` | `ChatTarget \| null` | `null` for voice agents. |

```
ChatTarget (output): { url: string, format: "openai" | "simple", model: string | null, has_auth: boolean }
ChatTargetInput:     { url: string, format: "openai" | "simple" = "openai", model?: string | null, auth_header?: string | null }
```

- `auth_header` is the full `Authorization` value (for example `Bearer sk-...`). It is **write-only**: never returned, logged, put in a scenario snapshot, a call event, an audit log or an error message. Only `has_auth` comes back. Omitting it on update keeps the stored value; `null` clears it. Changing the URL's origin clears it unless a new one is sent in the same request, so a saved key can't be sent to a different host.
- `AgentCreate`: `channel` defaults to `"voice"`. Voice requires `phone_number` and rejects `chat`; chat requires `chat` and rejects `phone_number`. Failures are 422 `validation_error`.
- `AgentUpdate`: accepts `chat`. The channel can't be changed after creation.
- `Call` and `Run` gain `channel: "voice" | "chat"`. `Run` takes it from the agent; `Call` from its snapshot (missing means `voice`).
- `POST /agents/{id}/chat-message`, operation `sendAgentChatMessage`, permission `test`:
  - Request `{ messages: [{ role: "user" | "assistant", content: string }] }`, 1 to 20 messages, each up to 4000 characters, the last one from `user`.
  - Response `{ reply: string, latency_ms: int }`.
  - It lets a person type to their own chatbot by hand: check the connection, or poke at it before a run. Nothing is stored.
  - Needs the agent to be authorised (403 `not_authorised_number`, as for calls). Voice agents get 422. Rate limit: 20 a minute per workspace (the pattern in `preview_heckler`). When the chatbot fails, return 502 `chat_agent_error` with a plain-language message that says what went wrong (couldn't connect, timed out, HTTP status, or a reply we couldn't read). Never include the response body or the key.
- `POST /agents/{id}/test-call` works for chat agents too: it sends one message and `answered` is true if a readable reply came back.

### What Heckle sends to the chatbot

`POST <url>`, JSON, `Authorization` when set, full history each time, so the chatbot can be stateless.

- `openai`: `{ "model": <model or "default">, "messages": [{role, content}...], "stream": false }`. Reply is `choices[0].message.content`.
- `simple`: `{ "session_id": <call id>, "message": <latest user text>, "messages": [...] }`. Reply is the first string found at `reply`, `message`, `response`, `text` or `output`.

## B23 backend (`apps/api`, `contracts`)

1. **Migration 0014** and models: `agents.channel` (server default `voice`), `phone_number` nullable, `chat_url`, `chat_format`, `chat_model`, `chat_auth_encrypted`. Check constraint: voice has a phone number and no chat URL; chat has a URL and no phone number. Downgrade must work (it may delete chat agents' rows only if there are none; otherwise fail clearly).
2. **Encrypting the key.** Store `auth_header` encrypted with Fernet (`cryptography` is already installed through pyjwt; add it as a direct dependency if it isn't one). Derive the key with HKDF-SHA256 from the existing `API_KEY_PEPPER` secret with a fixed `info` string. No new secret. Creating a chat agent with a key when the pepper is empty is a clear 422.
3. **Safe HTTP.** Move `public_address`, `resolve_target` and the pinned-address request out of `workers/alerts.py` into a shared module (for example `heckle/core/outbound.py`) and use it for both; alerts keep their messages and tests. For chat: HTTPS only outside `dev`, no redirects, `trust_env=False`, resolve and pin **on every request** (not only at save time), 20-second timeout per reply, response body capped at 256 KB while streaming, reply text capped at 8192 characters. Validate the URL when the agent is saved as well.
4. **Session.** Add a `ChatTelephony` provider in `heckle/telephony/chat.py` implementing `TelephonyProvider`, modelled on `SimulatedTelephony`: a relay object feeds `run_session`, with the bot's replies as `prompt` messages. Differences from a call:
   - The heckler **speaks first**: there is no greeting. Extend the heckler so that the opening message doesn't need an agent turn. Don't fake an agent "Hello" turn in the transcript, since the judge would treat it as evidence.
   - No barge-in, no speech delays, no DTMF. `interruption_rate` has no effect in chat.
   - Wording: the prompts say "caller", "speech", "voice agent" and "call". For chat use "user", "typed message", "chatbot" and "conversation", and let the model write like someone typing. The closing line stays polite; keep the program-owned beats (open, answer, change, read_back, close) and their fact checks exactly as they are.
   - The `setup` event has `target="chat"`, `channel="chat"`, `simulated=False`. Provider ids use a `chat_` prefix.
   - If the chatbot fails mid-conversation, retry once for a connection error or 5xx, then end with reason `agent_error`. A chatbot that never answered is `COULDNT_CONNECT`. One that broke after at least one reply is judged as far as it got; don't invent a verdict from a missing reply.
5. **Choose by channel, not by mode.** A chat call goes through `ChatTelephony` whatever `TELEPHONY_MODE` is. Go through **every** `telephony_mode` check in `api/` and `workers/` (dial, hang-up, cost reservation, estimates, credits, free-plan slot, `expects_recording`, metering, report evidence) and make it per call or agent. For chat: no phone parsing, no phone credits, no telephony cost, no recording wait; LLM cost is still recorded and the run budget still applies. The concurrency lease keys on the agent id instead of the phone number. The snapshot stores `channel`, and the URL is compared at dial time as `target_number` is today; the key is read from the agent at dial time.
6. **Authorisation.** A chat agent needs the same ownership attestation before it can be tested. Changing its URL clears the attestation. The audit entry records the URL, not the key.
7. **Judge.** Analysis and generation get the channel and use chat wording. Scenario generation for a chat agent must not produce phone-only scenarios (background noise, hold music, interrupting mid-sentence). Latency for chat is reply time from sending to receiving.
8. **Demo chatbot.** Add a small `heckle.tools.fake_chatbot` FastAPI app wrapping the existing `BookingAgent` in both formats, for local runs and tests.
9. **Tests**, no internet: create and update validation, the key never appearing in any response, event, snapshot or log, key cleared when the origin changes, private addresses and redirects refused, both formats, size and time limits, a full chat run to verdict in both telephony modes, no credits used, failures before and after the first reply, locked-test replay, cancel, and downgrade. Regenerate `contracts/openapi.json`.

## F17 frontend (`apps/web`)

1. **New agent flow:** the first step asks what to test, "Voice agent" or "Chatbot", as two large radio cards. Chatbot shows endpoint URL, format (OpenAI-compatible or simple JSON), an optional model, and an optional Authorization header (password field, with a note that it is stored encrypted and never shown again). Show a short copyable example of the request Heckle sends and the reply it expects. The attestation step says "endpoint" instead of "number". The test step sends one message.
2. **Try it yourself:** on a chat agent's page, a small chat panel where a person types and sees the reply and its time. Enter sends, Shift+Enter adds a line. It has loading, error and empty states, a Clear button, and announces new replies to screen readers. Uses `POST /agents/{id}/chat-message`. Nothing is kept after leaving the page, and the panel says so.
3. **Everywhere an agent, run or call is shown:** a small channel label (icon and text, not colour alone). Chat shows the endpoint's host where voice shows the number. Chat conversations say "conversation", "message" and "reply time"; hide the audio player, interruptions and call minutes. Hide the interruption dial's effect with a one-line note where a heckler is picked for a chat agent.
4. **Edit a chat agent:** change the URL, format, model or key ("Key saved. Replace or remove").
5. **Copy:** the landing page and metadata say Heckle tests voice agents and chatbots. Keep the voice-first story and the existing layout.
6. **Mocks:** one chat agent with a finished run and a finding, plus the new endpoint, so mock mode shows the whole feature.
7. **Tests:** unit tests and Playwright for creating a chatbot, trying it by hand, a chat run page, axe in light and dark, and 390 px. Run the **whole** Playwright suite, not only the new file.

## Out of scope

Embedded website widgets with no API, WebSocket or streaming chatbots, Slack or WhatsApp bots, images and attachments.
