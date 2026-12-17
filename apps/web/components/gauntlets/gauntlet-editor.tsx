"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, Field, Icon } from "@heckle/ui";
import { usePermissions } from "@/lib/auth/permissions";
import { api, ApiError, unwrap, type Schemas } from "@/lib/api/client";
import { qk, useCreateScenario, useDeleteScenario, useGetAgent, useGetGauntlet, useListHecklers, useUpdateGauntlet } from "@/lib/api/hooks";
import { PageHeader } from "@/components/shell/page-header";
import { QueryState } from "@/components/shell/query-state";
import { EmptyState } from "@/components/shell/empty-state";
import { ConfirmDialog } from "./overlay";
import { GeneratingGauntlet, GenerationFailed } from "./generation-state";
import { ScenarioCard, validateScenario, type ScenarioErrors } from "./scenario-card";
import { useDirtyGuard } from "./use-dirty-guard";
import "../agents/agents.css";

type Scenario = Schemas["Scenario"];
type Gauntlet = Schemas["Gauntlet"];

interface Draft {
  name: string;
  scenarios: Scenario[];
  /** Server ids marked for deletion on save. */
  removed: string[];
}

const NEW_PREFIX = "new_";
const isNew = (s: Scenario) => s.id.startsWith(NEW_PREFIX);
const fields = ({ id: _id, gauntlet_id: _g, ...rest }: Scenario) => {
  void _id;
  void _g;
  return JSON.stringify(rest);
};
const toDraft = (g: Gauntlet): Draft => ({ name: g.name, scenarios: g.scenarios, removed: [] });

function changedScenarios(base: Gauntlet, draft: Draft): Set<string> {
  const before = new Map(base.scenarios.map((s) => [s.id, fields(s)]));
  return new Set(draft.scenarios.filter((s) => isNew(s) || before.get(s.id) !== fields(s)).map((s) => s.id));
}

export function GauntletEditor({ id }: { id: string }) {
  const q = useGetGauntlet(id);
  return (
    <QueryState query={q}>
      {(g) =>
        g.generation_status === "queued" ? (
          <>
            <PageHeader index="002" eyebrow="Gauntlet" title={g.name} description="Writing scenarios for your agent." />
            <GeneratingGauntlet name={g.name} />
          </>
        ) : g.generation_status === "failed" ? (
          <>
            <PageHeader index="002" eyebrow="Gauntlet" title={g.name} description="Generation didn't finish." />
            <GenerationFailed gauntlet={g} />
          </>
        ) : (
          <Editor key={g.id} gauntlet={g} />
        )
      }
    </QueryState>
  );
}

function Editor({ gauntlet }: { gauntlet: Gauntlet }) {
  const hecklers = useListHecklers();
  const { can, why } = usePermissions();
  const mayEdit = can("tester");
  const createScenario = useCreateScenario(gauntlet.id);
  const deleteScenario = useDeleteScenario();
  const updateGauntlet = useUpdateGauntlet(gauntlet.id);
  const agent = useGetAgent(gauntlet.agent_id);

  const [base, setBase] = useState<Gauntlet>(gauntlet);
  const [draft, setDraft] = useState<Draft>(() => toDraft(gauntlet));
  const [editing, setEditing] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, ScenarioErrors>>({});
  const [confirmDelete, setConfirmDelete] = useState<Scenario | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [version, setVersion] = useState(0); // remounts cards after a discard so uncontrolled text resets
  const [seq, setSeq] = useState(0);
  /** Bumped per scenario when it is regenerated, so its card remounts with the new text. */
  const [regen, setRegen] = useState<Record<string, number>>({});

  const changed = useMemo(() => changedScenarios(base, draft), [base, draft]);
  const dirty = draft.name !== base.name || draft.removed.length > 0 || changed.size > 0;
  const guard = useDirtyGuard(dirty);
  const hk = hecklers.data?.items ?? [];

  useEffect(() => {
    if (dirty) setSaved(false);
  }, [dirty]);

  const update = (next: Scenario) => setDraft((d) => ({ ...d, scenarios: d.scenarios.map((s) => (s.id === next.id ? next : s)) }));
  const toggleEdit = (sid: string) =>
    setEditing((e) => {
      const n = new Set(e);
      if (n.has(sid)) n.delete(sid);
      else n.add(sid);
      return n;
    });

  function add() {
    if (!hk.length) return;
    const sid = `${NEW_PREFIX}${seq}`;
    setSeq((n) => n + 1);
    const s: Scenario = {
      id: sid,
      gauntlet_id: gauntlet.id,
      title: "New scenario",
      heckler_id: hk[0].id,
      identity: { name: "Taylor Example", backstory: "A synthetic caller testing the configured workflow." },
      goal: "",
      expected_behaviour: "",
      pass_criteria: [],
      fail_conditions: [],
      required_steps: [],
      claims_to_watch_for: [],
      truth_facts: [],
      severity: "medium",
      max_call_duration_ms: 240_000,
    };
    setDraft((d) => ({ ...d, scenarios: [...d.scenarios, s] }));
    setEditing((e) => new Set(e).add(sid));
  }

  const qc = useQueryClient();
  const regenerated = useCallback((next: Scenario) => {
    void qc.invalidateQueries({ queryKey: qk.gauntlets });
    setBase((b) => ({ ...b, scenarios: b.scenarios.map((s) => (s.id === next.id ? next : s)) }));
    setDraft((d) => ({ ...d, scenarios: d.scenarios.map((s) => (s.id === next.id ? next : s)) }));
    setRegen((r) => ({ ...r, [next.id]: (r[next.id] ?? 0) + 1 }));
    setEditing((e) => {
      const n = new Set(e);
      n.delete(next.id);
      return n;
    });
  }, [qc]);

  function remove(s: Scenario) {
    setDraft((d) => ({ ...d, scenarios: d.scenarios.filter((x) => x.id !== s.id), removed: isNew(s) ? d.removed : [...d.removed, s.id] }));
    setErrors((e) => {
      const { [s.id]: _drop, ...rest } = e;
      void _drop;
      return rest;
    });
    setConfirmDelete(null);
  }

  function discard() {
    setDraft(toDraft(base));
    setEditing(new Set());
    setErrors({});
    setSaveError(null);
    setVersion((v) => v + 1);
  }

  async function save() {
    setSaveError(null);
    const found: Record<string, ScenarioErrors> = {};
    for (const s of draft.scenarios) {
      if (!changed.has(s.id)) continue;
      const e = validateScenario(s);
      if (Object.keys(e).length) found[s.id] = e;
    }
    setErrors(found);
    if (draft.name.trim() === "") {
      setSaveError("Give the gauntlet a name.");
      return;
    }
    if (Object.keys(found).length) {
      setEditing((e) => new Set([...e, ...Object.keys(found)]));
      setSaveError("Fix the highlighted scenarios before saving.");
      return;
    }

    setSaving(true);
    // Work on local copies so a mid-way failure keeps what already succeeded and can be retried.
    let b: Gauntlet = base;
    let d: Draft = draft;
    try {
      for (const sid of d.removed) {
        await deleteScenario.mutateAsync(sid);
        b = { ...b, scenarios: b.scenarios.filter((s) => s.id !== sid) };
        d = { ...d, removed: d.removed.filter((x) => x !== sid) };
      }
      for (const s of d.scenarios) {
        if (isNew(s)) {
          const { id: tmp, gauntlet_id: _g, ...body } = s;
          void _g;
          const made = await createScenario.mutateAsync(body);
          b = { ...b, scenarios: [...b.scenarios, made] };
          d = { ...d, scenarios: d.scenarios.map((x) => (x.id === tmp ? made : x)) };
          setEditing((e) => {
            const n = new Set(e);
            if (n.delete(tmp)) n.add(made.id);
            return n;
          });
        } else if (changedScenarios(b, d).has(s.id)) {
          const { id: sid, gauntlet_id: _g, ...body } = s;
          void _g;
          const next = await unwrap(api.PATCH("/scenarios/{id}", { params: { path: { id: sid } }, body }));
          b = { ...b, scenarios: b.scenarios.map((x) => (x.id === sid ? next : x)) };
          d = { ...d, scenarios: d.scenarios.map((x) => (x.id === sid ? next : x)) };
        }
      }
      if (d.name !== b.name) {
        const g = await updateGauntlet.mutateAsync({ name: d.name.trim() });
        b = { ...b, name: g.name };
        d = { ...d, name: g.name };
      }
      setSaved(true);
    } catch (e) {
      setSaveError(e instanceof ApiError ? `Couldn't save everything: ${e.message}` : "Couldn't save. Check your connection and try again.");
    } finally {
      setBase(b);
      setDraft(d);
      setSaving(false);
    }
  }

  return (
    <>
      <PageHeader
        index="002"
        eyebrow="Gauntlet"
        title={base.name}
        description={`${base.scenarios.length} scenario${base.scenarios.length === 1 ? "" : "s"}, each paired with a heckler. Edit anything, then save.`}
        actions={
          mayEdit ? (
            <Button as={Link} href={`/runs/new?gauntlet=${gauntlet.id}`} variant="primary" arrow>
              Start a run
            </Button>
          ) : undefined
        }
      />

      <div className="editor-bar" role="region" aria-label="Gauntlet editor controls">
        <div style={{ flex: "1 1 220px", minWidth: 0 }}>
          <Field label="Gauntlet name" disabled={!mayEdit} value={draft.name} onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))} />
        </div>
        <div className="row">
          <span className="live-note" role="status" data-testid="dirty-status">
            {saving ? "Saving…" : dirty ? "Unsaved changes" : saved ? "All changes saved" : "No changes"}
          </span>
          <Button variant="secondary" icon="plus" onClick={add} disabled={!hk.length || saving || !mayEdit} title={mayEdit ? undefined : why("tester")}>
            Add scenario
          </Button>
          <Button variant="ghost" onClick={discard} disabled={!dirty || saving || !mayEdit}>
            Discard
          </Button>
          <Button variant="primary" icon="check" onClick={() => void save()} loading={saving} disabled={!dirty || !mayEdit}>
            Save changes
          </Button>
        </div>
      </div>

      {saveError ? (
        <div className="notice notice--error" role="alert">
          <Icon name="alert" size={16} />
          <p>{saveError}</p>
        </div>
      ) : null}
      {hecklers.isError ? (
        <div className="notice notice--error" role="alert">
          <Icon name="alert" size={16} />
          <p>Couldn&apos;t load the hecklers, so scenarios can&apos;t be edited or added.</p>
          <Button size="s" variant="secondary" onClick={() => void hecklers.refetch()}>
            Try again
          </Button>
        </div>
      ) : null}

      {draft.scenarios.length === 0 ? (
        <EmptyState icon="grid" title="No scenarios" body="Add a scenario to give this gauntlet something to run." />
      ) : (
        <ul className="scenarios" aria-label="Scenarios">
          {draft.scenarios.map((s, i) => (
            <ScenarioCard
              key={`${s.id}-${version}-${regen[s.id] ?? 0}`}
              scenario={s}
              index={i}
              hecklers={hk}
              editing={editing.has(s.id) && hk.length > 0}
              dirty={changed.has(s.id)}
              errors={errors[s.id]}
              onChange={update}
              onToggleEdit={() => toggleEdit(s.id)}
              onDelete={() => setConfirmDelete(s)}
              canRegenerate={!isNew(s) && !changed.has(s.id) && !saving}
              onRegenerated={regenerated}
              readOnly={!mayEdit}
              chat={agent.data?.channel === "chat"}
            />
          ))}
        </ul>
      )}

      {confirmDelete ? (
        <ConfirmDialog
          title="Delete this scenario?"
          body={`"${confirmDelete.title || "Untitled"}" will be removed from the gauntlet when you save.`}
          confirmLabel="Delete scenario"
          danger
          onConfirm={() => remove(confirmDelete)}
          onCancel={() => setConfirmDelete(null)}
        />
      ) : null}
      {guard.pending ? (
        <ConfirmDialog
          title="Leave without saving?"
          body="You have unsaved changes to this gauntlet. If you leave now they will be lost."
          confirmLabel="Leave and discard"
          cancelLabel="Keep editing"
          danger
          onConfirm={guard.leave}
          onCancel={guard.stay}
        />
      ) : null}
    </>
  );
}
