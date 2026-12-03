# PoC-A results

The offline simulator exercises the production relay WebSocket with a signed call token and a scripted T1 clinic booking agent. Both personas wait for an agent greeting, request 3 PM, switch to 4 PM once the agent offers the original slot, request a read-back, and end the relay session. The model can stream a short lead-in. The runtime supplies the booking facts and sends a scripted line on refusal.

| Offline run | Claim Check | Receipt validation | Interruption attempts |
| --- | --- | --- | --- |
| Mind-Changer, bug on | Contradicted, High severity | Passed | 0 |
| Mind-Changer, bug off | Consistent | Passed | 0 |
| Interrupter, bug off | Consistent | Passed | 1 before the final agent transcript |

The test suite also covers a silent agent hitting the time limit, termination after stalled turns, replay rejection, the refusal fallback, and rejection of fabricated quotes, out-of-range timestamps and missing audio alignment.

## Run the simulator

Run these commands from `apps/api`.

```sh
uv run python -m heckle.tools.relay_simulator --offline --persona mind_changer --agent-bug on
uv run python -m heckle.tools.relay_simulator --offline --persona mind_changer --agent-bug off
uv run python -m heckle.tools.relay_simulator --offline --persona interrupter --agent-bug off
```

Each invocation writes `events.jsonl`, `receipt.md` and `result.json` under `runs/<call_id>/` and appends a row to `runs/poc-results.csv`. Use `--runs-dir` to change the output directory. With `GEMINI_API_KEY` configured, omit `--offline` to use Gemini for the heckler lead-ins and analysis. The agent remains scripted. Live turns use `LLM_FAST_MODEL` and analysis uses `LLM_SMART_MODEL`.

To reanalyse an existing run with the configured provider, use `uv run python -m heckle.judge.analysis runs/<call_id>`. Add `--audio-timeline <path>` when a JSON mapping from turn IDs to call-relative `start_ms` and `end_ms` is available. To append a saved result separately, use `uv run python -m heckle.tools.poc_results runs/<call_id>/result.json`.

## Remaining for real calls

- Wire outbound dialling and T1's own relay endpoint on phone numbers we are permitted to test. Use the signed token for the outbound call SID and leave the heckler welcome greeting unset. Enable partial prompts and turn-state metadata for the Interrupter. [Twilio ConversationRelay TwiML reference](https://www.twilio.com/docs/voice/twiml/connect/conversationrelay)
- Fetch dual-channel recordings and align VAD segments to the event log. Measure spoken turn latency, dead air and audible overlap. Cut audio snippets for receipts. The simulator records relay timing and interruption attempts.
- Run the Twilio experiments and record actual provider usage and call costs. Token fields are rough text-based estimates. Offline runs incur zero API cost, and Gemini simulator cost estimates use the optional rates supplied with `--llm-prices-per-million`.
- Regenerate the checked-in OpenAPI contract from the updated relay schema when changes outside `apps/api` are in scope.
