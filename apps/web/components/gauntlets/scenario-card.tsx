"use client";

import { useEffect } from "react";
import { Badge, Button, Eyebrow, Field, HecklerCard, Icon, Severity } from "@heckle/ui";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useGetScenarioRegeneration, useRegenerateScenario } from "@/lib/api/hooks";
import { SelectField, TextAreaField, lines } from "../agents/controls";
import "../agents/agents.css";

type Scenario = Schemas["Scenario"];
type Heckler = Schemas["Heckler"];

export interface ScenarioErrors {
  title?: string;
  goal?: string;
  expected_behaviour?: string;
  pass_criteria?: string;
  fail_conditions?: string;
  max_call_duration_ms?: string;
}

export function validateScenario(s: Scenario): ScenarioErrors {
  const e: ScenarioErrors = {};
  if (!s.title.trim()) e.title = "Give the scenario a title.";
  if (!s.goal.trim()) e.goal = "Say what the caller wants.";
  if (!s.expected_behaviour.trim()) e.expected_behaviour = "Describe what the agent should do.";
  if (!s.pass_criteria.length) e.pass_criteria = "Add at least one pass criterion.";
  if (!s.fail_conditions.length) e.fail_conditions = "Add at least one fail condition.";
  if (!(s.max_call_duration_ms >= 10_000 && s.max_call_duration_ms <= 600_000)) e.max_call_duration_ms = "Between 10 and 600 seconds.";
  return e;
}

const SEVERITIES: Scenario["severity"][] = ["critical", "high", "medium", "low"];
const seconds = (ms: number) => `${Math.round(ms / 1000)}s`;

function List({ items }: { items: string[] }) {
  return items.length ? (
    <ul>
      {items.map((i) => (
        <li key={i}>{i}</li>
      ))}
    </ul>
  ) : (
    <span className="muted">None</span>
  );
}

interface Props {
  scenario: Scenario;
  index: number;
  hecklers: Heckler[];
  editing: boolean;
  dirty: boolean;
  errors?: ScenarioErrors;
  onChange: (next: Scenario) => void;
  onToggleEdit: () => void;
  onDelete: () => void;
  /** Regenerating replaces the saved scenario, so it is offered only for saved, unedited scenarios. */
  canRegenerate?: boolean;
  /** Viewers see the scenario but can't change it. */
  readOnly?: boolean;
  onRegenerated?: (next: Scenario) => void;
  /** For a chatbot, interruptions have no effect, and the card says so. */
  chat?: boolean;
}

export function ScenarioCard({ scenario: s, index, hecklers, editing, dirty, errors = {}, onChange, onToggleEdit, onDelete, canRegenerate = false, onRegenerated, readOnly = false, chat = false }: Props) {
  const heckler = hecklers.find((h) => h.id === s.heckler_id);
  const set = <K extends keyof Scenario>(k: K, v: Scenario[K]) => onChange({ ...s, [k]: v });
  const n = String(index + 1).padStart(3, "0");

  // Regenerate: start the job, then poll it until the new scenario is ready.
  const start = useRegenerateScenario(s.id);
  const jobId = start.data?.job_id;
  const job = useGetScenarioRegeneration(s.id, jobId);
  const status = job.data?.status ?? start.data?.status;
  const running = start.isPending || (!!jobId && status === "queued" && !job.isError);
  const failed = start.isError || job.isError || status === "failed";
  const ready = status === "ready" ? job.data?.scenario : null;
  useEffect(() => {
    if (ready) onRegenerated?.(ready);
  }, [ready, onRegenerated]);

  return (
    <li className={`scn${dirty ? " is-dirty" : ""}`} data-testid="scenario-card" aria-label={`Scenario ${index + 1}: ${s.title || "Untitled"}`}>
      <div className="scn__main">
        <div className="scn__head">
          <div>
            <Eyebrow index={n}>Scenario</Eyebrow>
            {editing ? null : <h3 className="scn__title">{s.title}</h3>}
          </div>
          <div className="scn__actions">
            {dirty ? <Badge tone="warn">Unsaved</Badge> : null}
            {readOnly ? null : (
              <>
            <Button variant="secondary" size="s" icon={editing ? "check" : "list"} onClick={onToggleEdit} aria-label={`${editing ? "Done editing" : "Edit"} scenario ${index + 1}`}>
              {editing ? "Done" : "Edit"}
            </Button>
            <Button
              variant="ghost"
              size="s"
              icon="bolt"
              loading={running}
              disabled={!canRegenerate || running}
              title={canRegenerate ? undefined : "Save your changes to this scenario first"}
              aria-label={`Regenerate scenario ${index + 1}`}
              onClick={() => start.mutate()}
            >
              {running ? "Regenerating…" : "Regenerate"}
            </Button>
            <Button variant="danger" size="s" icon="cross" onClick={onDelete} aria-label={`Delete scenario ${index + 1}`}>
              Delete
            </Button>
              </>
            )}
          </div>
        </div>

        {running ? (
          <p className="live-note" role="status">
            Writing a fresh version of this scenario…
          </p>
        ) : null}
        {failed ? (
          <div className="notice notice--error" role="alert" data-testid="regenerate-error">
            <Icon name="alert" size={16} />
            <p>
              {start.error instanceof ApiError ? start.error.message : (job.data?.generation_error ?? "Couldn't write a new version of this scenario. Nothing was changed.")}
            </p>
            <Button variant="secondary" size="s" onClick={() => start.mutate()} disabled={running}>
              Try again
            </Button>
          </div>
        ) : null}

        {editing ? (
          <div className="stack">
            <Field label="Title" value={s.title} onChange={(e) => set("title", e.target.value)} error={errors.title} />
            <div className="grid-2">
              <SelectField label="Heckler" hint={chat ? "Interruptions have no effect in a chatbot conversation." : undefined} value={s.heckler_id} onChange={(e) => set("heckler_id", e.target.value)}>
                {hecklers.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.name}
                  </option>
                ))}
              </SelectField>
              <SelectField label="Severity" value={s.severity} onChange={(e) => set("severity", e.target.value as Scenario["severity"])}>
                {SEVERITIES.map((v) => (
                  <option key={v} value={v}>
                    {v[0].toUpperCase() + v.slice(1)}
                  </option>
                ))}
              </SelectField>
            </div>
            <TextAreaField label="Goal" rows={2} value={s.goal} onChange={(e) => set("goal", e.target.value)} error={errors.goal} />
            <TextAreaField label="Expected behaviour" rows={2} value={s.expected_behaviour} onChange={(e) => set("expected_behaviour", e.target.value)} error={errors.expected_behaviour} />
            <div className="grid-2">
              <TextAreaField label="Pass criteria" hint="One per line." rows={3} defaultValue={s.pass_criteria.join("\n")} onChange={(e) => set("pass_criteria", lines(e.target.value))} error={errors.pass_criteria} />
              <TextAreaField label="Fail conditions" hint="One per line." rows={3} defaultValue={s.fail_conditions.join("\n")} onChange={(e) => set("fail_conditions", lines(e.target.value))} error={errors.fail_conditions} />
            </div>
            <div className="grid-2">
              <TextAreaField label="Claims to watch" hint="One per line. Things the agent may say happened." rows={2} defaultValue={s.claims_to_watch_for.join("\n")} onChange={(e) => set("claims_to_watch_for", lines(e.target.value))} />
              <Field
                label="Max call length (seconds)"
                type="number"
                inputMode="numeric"
                min={10}
                max={600}
                value={Math.round(s.max_call_duration_ms / 1000)}
                onChange={(e) => set("max_call_duration_ms", Math.round(Number(e.target.value) * 1000))}
                error={errors.max_call_duration_ms}
              />
            </div>
          </div>
        ) : (
          <dl className="scn__fields">
            <div className="scn__wide">
              <dt>Goal</dt>
              <dd>{s.goal}</dd>
            </div>
            <div className="scn__wide">
              <dt>Expected behaviour</dt>
              <dd>{s.expected_behaviour}</dd>
            </div>
            <div>
              <dt>Pass criteria</dt>
              <dd>
                <List items={s.pass_criteria} />
              </dd>
            </div>
            <div>
              <dt>Fail conditions</dt>
              <dd>
                <List items={s.fail_conditions} />
              </dd>
            </div>
            <div>
              <dt>Claims to watch</dt>
              <dd>
                <List items={s.claims_to_watch_for} />
              </dd>
            </div>
            <div>
              <dt>Severity · Max length</dt>
              <dd className="row">
                <Severity level={s.severity} />
                <span className="hk-mono">{seconds(s.max_call_duration_ms)}</span>
              </dd>
            </div>
          </dl>
        )}
      </div>
      <div className="scn__side">
        {heckler ? (
          <HecklerCard
            name={heckler.name}
            attitude={heckler.attitude}
            traits={[heckler.traits.goal_style, heckler.traits.pace].filter(Boolean)}
            tests={heckler.what_it_tests}
            seed={(hecklers.indexOf(heckler) % 7) + 2}
          />
        ) : (
          <p className="muted">Heckler not found.</p>
        )}
      </div>
    </li>
  );
}
