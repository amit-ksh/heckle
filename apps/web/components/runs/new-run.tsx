"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Button, Eyebrow, Field, Frame, Icon } from "@heckle/ui";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useCreateRun, useGetAgent, useGetGauntlet } from "@/lib/api/hooks";
import { GeneratingGauntlet, GenerationFailed } from "@/components/gauntlets/generation-state";
import { billingRefusal } from "@/lib/billing/refusal";
import { clock, money } from "./format";

type S = Schemas;

/** Admission refusals from POST /runs, in plain language. */
export function admissionMessage(e: unknown): { title: string; body: string; code: string } {
  if (!(e instanceof ApiError)) return { title: "Couldn't reach Heckle", body: "Check your connection and try again.", code: "network_error" };
  const reason = typeof e.details.reason === "string" ? e.details.reason : undefined;
  switch (e.code) {
    case "budget_exceeded": {
      const est = typeof e.details.estimated_cost_cents === "number" ? ` The estimate is ${money(e.details.estimated_cost_cents)}.` : "";
      return { title: "Over budget", body: `${e.message}.${est} Raise the budget or run fewer scenarios.`, code: e.code };
    }
    case "plan_limit": {
      const why = reason === "concurrency_limit" ? "Too many calls are already in progress." : reason === "monthly_minute_limit" ? "This would pass your monthly call minutes." : "";
      return { title: "Plan limit reached", body: `${e.message}. ${why}`.trim(), code: e.code };
    }
    case "not_authorised_number":
      return { title: "Not authorised", body: `${e.message}. Heckle only calls numbers you own or have permission to test.`, code: e.code };
    case "blocked_number":
      return { title: "Number blocked", body: `${e.message}. Emergency, premium-rate and short-code numbers are never called.`, code: e.code };
    default:
      return { title: "Run refused", body: e.message, code: e.code };
  }
}

export function NewRun() {
  const params = useSearchParams();
  const gauntletId = params.get("gauntlet") ?? undefined;
  const g = useGetGauntlet(gauntletId, { fresh: true });

  if (!gauntletId) {
    return (
      <EmptyState icon="grid" title="Choose a gauntlet first" body="Pick a gauntlet, then start a run from it." action={{ label: "Open gauntlets", href: "/gauntlets" }} />
    );
  }
  return (
    <QueryState query={g}>
      {(gauntlet) => {
        if (gauntlet.generation_status === "queued") return <GeneratingGauntlet name={gauntlet.name} />;
        if (gauntlet.generation_status === "failed") return <GenerationFailed gauntlet={gauntlet} />;
        if (gauntlet.scenarios.length === 0) {
          return (
            <EmptyState
              icon="grid"
              title="This gauntlet has no scenarios"
              body="Add at least one scenario in the editor, then start a run."
              action={{ label: "Open the gauntlet editor", href: `/gauntlets/${gauntlet.id}` }}
            />
          );
        }
        // Keyed by the scenario ids so a refetch that changes them resets the picker.
        return <Form key={`${gauntlet.id}:${gauntlet.scenarios.map((s) => s.id).join(",")}`} gauntlet={gauntlet} />;
      }}
    </QueryState>
  );
}

function Form({ gauntlet }: { gauntlet: S["Gauntlet"] }) {
  const router = useRouter();
  const agent = useGetAgent(gauntlet.agent_id);
  const create = useCreateRun();
  const estimateReq = useCreateRun();
  const [picked, setPicked] = useState<Set<string>>(() => new Set(gauntlet.scenarios.map((s) => s.id)));
  const [budget, setBudget] = useState("5.00");
  const [repeat, setRepeat] = useState(1);

  const version = agent.data?.latest_version ?? null;
  const chat = agent.data?.channel === "chat";
  const budgetCents = Math.round(Number(budget) * 100);
  const maxMs = useMemo(() => Math.max(60_000, ...gauntlet.scenarios.filter((s) => picked.has(s.id)).map((s) => s.max_call_duration_ms)), [gauntlet.scenarios, picked]);
  const valid = !!version && picked.size > 0 && Number.isFinite(budgetCents) && budgetCents > 0;
  const body = useMemo(
    () =>
      version
        ? {
            agent_version_id: version.id,
            gauntlet_id: gauntlet.id,
            scenario_ids: gauntlet.scenarios.length === picked.size ? null : [...picked],
            repeat,
            budget_cents: budgetCents,
            max_call_duration_ms: maxMs,
          }
        : null,
    [version, gauntlet, picked, budgetCents, maxMs, repeat],
  );

  // Ask for the estimate whenever the inputs change (debounced). confirm:false never starts a run.
  const { mutate: requestEstimate, reset: resetEstimate } = estimateReq;
  useEffect(() => {
    if (!valid || !body) {
      resetEstimate();
      return;
    }
    const t = setTimeout(() => requestEstimate({ ...body, confirm: false }), 250);
    return () => clearTimeout(t);
  }, [valid, body, requestEstimate, resetEstimate]);

  const est = estimateReq.data?.kind === "estimate" ? estimateReq.data : null;
  const refusalError = estimateReq.isError ? estimateReq.error : create.isError ? create.error : null;
  const refusal = refusalError ? admissionMessage(refusalError) : null;
  const billing = refusalError ? billingRefusal(refusalError) : null;

  function start() {
    if (!body || !est) return;
    create.mutate(
      { ...body, confirm: true },
      { onSuccess: (r) => r.kind === "run" && router.push(`/runs/${r.id}`) },
    );
  }

  function toggle(id: string) {
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  }

  return (
    <div className="nr">
      <div className="nr__form">
        <Frame label="Run setup" labelIndex="001">
          <div className="nr__fields">
            <div className="hk-field">
              <span className="hk-field__label" id="nr-agent">
                Agent version
              </span>
              <select className="hk-input" aria-labelledby="nr-agent" value={version?.id ?? ""} disabled={!version} onChange={() => undefined}>
                {version ? (
                  <option value={version.id}>{`${agent.data?.name ?? "Agent"} · ${version.label} · ${version.notes}`}</option>
                ) : (
                  <option value="">{agent.isPending ? "Loading…" : "No version available"}</option>
                )}
              </select>
              <span className="hk-field__hint">The latest version is used.</span>
            </div>

            <fieldset className="nr__scenarios">
              <legend className="hk-field__label">{`Scenarios (${picked.size} of ${gauntlet.scenarios.length})`}</legend>
              {gauntlet.scenarios.map((s) => (
                <div key={s.id} className="nr__scn">
                  <input type="checkbox" id={`scn-${s.id}`} checked={picked.has(s.id)} onChange={() => toggle(s.id)} />
                  <label htmlFor={`scn-${s.id}`}>
                    <b>{s.title}</b>
                    <span className="hk-table__sub">{s.expected_behaviour}</span>
                  </label>
                </div>
              ))}
            </fieldset>

            <div className="nr__row">
              <div className="hk-field">
                <label className="hk-field__label" htmlFor="nr-repeat">
                  Repeat count
                </label>
                <select id="nr-repeat" className="hk-input" value={repeat} onChange={(e) => setRepeat(Number(e.target.value))}>
                  {[1, 2, 3, 4, 5].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
                <span className="hk-field__hint">{chat ? "Conversations" : "Calls"} per scenario. More passes show how consistent the agent is.</span>
              </div>
              <Field
                label="Budget (USD)"
                inputMode="decimal"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                error={!Number.isFinite(budgetCents) || budgetCents <= 0 ? "Enter a budget above zero." : undefined}
                hint="The run stops before it passes this."
              />
            </div>
          </div>
        </Frame>
      </div>

      <aside className="nr__est" aria-label="Estimate">
        <Frame tone="night" label="Estimate" labelIndex="002" stipple>
          <div className="nr__estin" aria-live="polite">
            {billing ? (
              <div className="nr__refuse" role="alert" data-code={billing.code} data-testid="credits-refusal">
                <Icon name="lock" size={20} />
                <div>
                  <b>{billing.title}</b>
                  <p>{billing.body}</p>
                  {billing.needed !== undefined ? (
                    <dl className="nr__stats">
                      <div>
                        <dt>Credits needed</dt>
                        <dd data-testid="credits-needed">{billing.needed}</dd>
                      </div>
                      <div>
                        <dt>Credits remaining</dt>
                        <dd data-testid="credits-left">{billing.remaining ?? 0}</dd>
                      </div>
                    </dl>
                  ) : null}
                  <Button as={Link} href={billing.href} variant="primary" size="s" arrow>
                    {billing.cta}
                  </Button>
                  <span className="hk-mono">{billing.code}</span>
                </div>
              </div>
            ) : refusal ? (
              <div className="nr__refuse" role="alert" data-code={refusal.code}>
                <Icon name="alert" size={20} />
                <div>
                  <b>{refusal.title}</b>
                  <p>{refusal.body}</p>
                  <span className="hk-mono">{refusal.code}</span>
                </div>
              </div>
            ) : est ? (
              <dl className="nr__stats">
                <div>
                  <dt>Estimated cost</dt>
                  <dd>{money(est.estimated_cost_cents)}</dd>
                </div>
                <div>
                  <dt>{chat ? "Conversations" : "Calls"}</dt>
                  <dd>{est.call_count}</dd>
                </div>
                <div>
                  <dt>Max duration</dt>
                  <dd>{clock(est.estimated_duration_ms)}</dd>
                </div>
                <div>
                  <dt>Budget</dt>
                  <dd>{money(est.budget_cents)}</dd>
                </div>
              </dl>
            ) : (
              <p className="nr__wait">{valid ? "Working out the estimate…" : "Pick at least one scenario and a budget."}</p>
            )}
          </div>
        </Frame>
        <div className="hk-row">
          <Button variant="primary" size="l" icon="play" disabled={!est || !!refusal} loading={create.isPending} onClick={start}>
            Start run
          </Button>
          <Button as={Link} href="/gauntlets" variant="ghost" size="l">
            Cancel
          </Button>
        </div>
        <Eyebrow>{chat ? "Heckle only messages endpoints you own or have permission to test." : "Heckle only calls numbers you own or have permission to test."}</Eyebrow>
      </aside>
    </div>
  );
}
