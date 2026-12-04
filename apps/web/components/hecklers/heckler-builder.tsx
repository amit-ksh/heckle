"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Badge, Button, Field, Frame, HecklerCard, Icon, TranscriptTurn } from "@heckle/ui";
import { SelectField, TextAreaField } from "@/components/agents/controls";
import { hecklerChips } from "@/components/gauntlets/hecklers-library";
import { ConfirmDialog } from "@/components/gauntlets/overlay";
import { useDirtyGuard } from "@/components/gauntlets/use-dirty-guard";
import { clock } from "@/components/runs/format";
import { EmptyState } from "@/components/shell/empty-state";
import { PageHeader } from "@/components/shell/page-header";
import { QueryState } from "@/components/shell/query-state";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useCreateHeckler, useDeleteHeckler, useListHecklerVoices, useListHecklers, usePreviewHeckler, useUpdateHeckler } from "@/lib/api/hooks";
import { ForbiddenNotice, requiredRole, usePermissions } from "@/lib/auth/permissions";
import { FeaturePrompt, RefusalPrompt } from "@/components/billing/upgrade-prompt";
import { billingRefusal } from "@/lib/billing/refusal";
import { usePlan } from "@/lib/billing/use-plan";
import { DIAL_DEFS, dialReadout, type DialKey } from "./dials";
import { BLANK_FACT, BLANK_FORM, formFrom, formFromBase, overrides, toBody, validate, type FormErrors, type HecklerForm, type OverrideKey } from "./form";
import { SecurityBadge } from "./shield";
import "../agents/agents.css";
import "./hecklers.css";

type Heckler = Schemas["Heckler"];

/** `/hecklers/new` (optionally `?base=<id>`) and `/hecklers/[id]/edit`. */
export function HecklerBuilder({ id }: { id?: string }) {
  const q = useListHecklers(100);
  return (
    <QueryState query={q}>
      {({ items }) => {
        const editing = id ? items.find((h) => h.id === id) : undefined;
        if (id && !editing) {
          return <EmptyState icon="users" title="Heckler not found" body="It may have been deleted." action={{ label: "Back to hecklers", href: "/hecklers" }} />;
        }
        return <Builder all={items} editing={editing} />;
      }}
    </QueryState>
  );
}

/** Marks a field whose value differs from the base heckler. */
function Mark({ on }: { on: boolean }) {
  return on ? (
    <span className="hb__mark">
      <Badge tone="lime">overridden</Badge>
    </span>
  ) : null;
}

function Builder({ all, editing }: { all: Heckler[]; editing?: Heckler }) {
  const params = useSearchParams();
  const { can, why } = usePermissions();
  const { allows } = usePlan();
  const roleOk = can("tester");
  const planOk = allows("custom_hecklers");
  const mayEdit = roleOk && planOk;
  const library = all.filter((h) => h.is_library);

  // A library heckler can't be edited: offer a copy instead.
  if (editing?.is_library) {
    return (
      <>
        <PageHeader index="003" eyebrow="Hecklers" title={editing.name} description="Library hecklers are the same for everyone, so they can't be edited." />
        <div className="notice" role="status">
          <p>Duplicate it to make your own version, then change anything you like.</p>
        </div>
        <div className="row">
          <Button as={Link} href={`/hecklers/new?base=${editing.id}`} variant="primary" icon="plus">
            Duplicate to customise
          </Button>
          <Button as={Link} href="/hecklers" variant="ghost">
            Back to hecklers
          </Button>
        </div>
      </>
    );
  }

  const startBase = !editing ? library.find((h) => h.id === params.get("base")) : undefined;
  return <Form key={editing?.id ?? startBase?.id ?? "new"} all={all} editing={editing} startBase={startBase} mayEdit={mayEdit} roleOk={roleOk} planOk={planOk} whyNot={planOk ? why("tester") : "Custom hecklers need the Pro plan"} />;
}

function Form({ all, editing, startBase, mayEdit, roleOk, planOk, whyNot }: { all: Heckler[]; editing?: Heckler; startBase?: Heckler; mayEdit: boolean; roleOk: boolean; planOk: boolean; whyNot: string }) {
  const router = useRouter();
  const library = all.filter((h) => h.is_library);
  const voices = useListHecklerVoices();
  const create = useCreateHeckler();
  const update = useUpdateHeckler(editing?.id ?? "");
  const del = useDeleteHeckler();
  const preview = usePreviewHeckler();

  const initialForm = useMemo(() => (editing ? formFrom(editing) : startBase ? formFromBase(startBase) : BLANK_FORM), [editing, startBase]);
  const [form, setForm] = useState<HecklerForm>(initialForm);
  const [baseId, setBaseId] = useState<string | null>(editing?.base_heckler_id ?? startBase?.id ?? null);
  const [saved, setSaved] = useState<Heckler | undefined>(editing);
  const [snapshot, setSnapshot] = useState(() => JSON.stringify([initialForm, editing?.base_heckler_id ?? startBase?.id ?? null]));
  const [errors, setErrors] = useState<FormErrors>({});
  const [saveError, setSaveError] = useState<unknown>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [bug, setBug] = useState(false);
  const [justSaved, setJustSaved] = useState(false);

  const dirty = JSON.stringify([form, baseId]) !== snapshot;
  const guard = useDirtyGuard(dirty);
  const base = baseId ? all.find((h) => h.id === baseId) : undefined;
  const ov = overrides(form, base);
  const set = <K extends keyof HecklerForm>(k: K, v: HecklerForm[K]) => {
    setJustSaved(false);
    setForm((f) => ({ ...f, [k]: v }));
  };

  function chooseBase(h: Heckler | null) {
    setJustSaved(false);
    setBaseId(h?.id ?? null);
    setForm(h ? { ...formFromBase(h), name: form.name.trim() || `${h.name} (custom)` } : { ...BLANK_FORM, name: form.name });
  }

  /** Saves (creates or updates). Resolves with the saved heckler, or null when invalid or refused. */
  async function save(): Promise<Heckler | null> {
    const e = validate(form);
    setErrors(e);
    if (Object.keys(e).length) return null;
    setSaveError(null);
    try {
      const body = toBody(form, baseId);
      const h = saved ? await update.mutateAsync(body) : await create.mutateAsync(body);
      setSaved(h);
      setSnapshot(JSON.stringify([form, baseId]));
      setJustSaved(true);
      // Keep this page mounted (so the preview stays) but move the address to the edit page.
      if (!saved) window.history.replaceState(null, "", `/hecklers/${h.id}/edit`);
      return h;
    } catch (err) {
      setSaveError(err);
      return null;
    }
  }

  async function tryIt() {
    // Previews run the saved heckler, so unsaved changes are saved first.
    const h = saved && !dirty ? saved : await save();
    if (!h) return;
    preview.mutate({ id: h.id, body: { simulated_security_bug: form.category === "security" && bug } });
  }

  const busy = create.isPending || update.isPending;
  const security = form.category === "security";
  // The contract doesn't return a preview cost yet. When the API adds `cost_cents`, show it; until then keep the generic note.
  const costCents = (preview.data as { cost_cents?: unknown } | undefined)?.cost_cents;
  const previewCost = typeof costCents === "number" && Number.isFinite(costCents) ? `$${(costCents / 100).toFixed(costCents < 100 ? 3 : 2)}` : null;
  const turns = preview.data?.turns ?? [];
  const changes = preview.data?.truth_changes ?? [];
  const name = form.name.trim() || "Heckler";

  return (
    <>
      <PageHeader
        index="003"
        eyebrow="Hecklers"
        title={saved ? `Edit ${saved.name}` : "New heckler"}
        description="Start from a library heckler, then turn the dials. Preview the call before you pay for one."
        actions={
          <>
            <span className="live-note" role="status" data-testid="builder-status">
              {busy ? "Saving…" : dirty ? "Unsaved changes" : justSaved ? "Saved" : ""}
            </span>
            {saved ? (
              <Button variant="danger" icon="cross" onClick={() => setConfirmDelete(true)} disabled={!mayEdit} title={mayEdit ? undefined : whyNot}>
                Delete heckler
              </Button>
            ) : null}
            <Button variant="primary" icon="check" loading={busy} disabled={!mayEdit || (!!saved && !dirty)} title={mayEdit ? undefined : whyNot} onClick={() => void save()}>
              {saved ? "Save changes" : "Save heckler"}
            </Button>
          </>
        }
      />

      {!planOk ? <FeaturePrompt feature="custom_hecklers" why="Build your own hecklers, with your own dials, truth facts and opening lines. Library hecklers stay free to use." /> : null}
      {planOk && !roleOk ? (
        <div className="notice" role="status">
          <p>
            <b>Read-only.</b> Viewers can look but not change hecklers. Ask a tester or an admin.
          </p>
        </div>
      ) : null}
      {saveError ? (
        billingRefusal(saveError) ? (
          <RefusalPrompt error={saveError} />
        ) : requiredRole(saveError) ? (
          <ForbiddenNotice error={saveError} />
        ) : (
          <div className="notice notice--error" role="alert">
            <Icon name="alert" size={16} />
            <p>{saveError instanceof ApiError ? saveError.message : "Couldn't save the heckler. Try again."}</p>
          </div>
        )
      ) : null}

      <div className="hb">
        <div className="hb__form">
          <Frame label="Base" labelIndex="001">
            <div className="hb__sec">
              <p className="muted" style={{ margin: 0 }}>
                Pick a library heckler to inherit from. Its values fill the form, and anything you change is marked overridden.
              </p>
              <ul className="hb__bases" aria-label="Base hecklers">
                <li>
                  <button type="button" className="hb__none heckler-btn" aria-pressed={baseId === null} onClick={() => chooseBase(null)} disabled={!mayEdit}>
                    <span className="hb__nonebody">
                      <b>Start from scratch</b>
                      <span className="muted">No base. You set everything.</span>
                    </span>
                  </button>
                </li>
                {library.map((h, i) => (
                  <li key={h.id} className="hb__basecard" data-selected={baseId === h.id}>
                    <HecklerCard index={String(i + 1).padStart(3, "0")} seed={i + 2} name={h.name} attitude={h.attitude} traits={hecklerChips(h)} />
                    <div className="hb__baserow">
                      <Button variant={baseId === h.id ? "primary" : "secondary"} size="s" aria-pressed={baseId === h.id} aria-label={`Use as base: ${h.name}`} onClick={() => chooseBase(h)} disabled={!mayEdit}>
                        Use as base
                      </Button>
                      {h.category === "security" ? <SecurityBadge /> : null}
                    </div>
                  </li>
                ))}
              </ul>
              {base ? (
                <p className="live-note" role="status">
                  {`Built on ${base.name}. ${ov.size ? `${ov.size} field${ov.size === 1 ? "" : "s"} overridden.` : "Nothing overridden yet."}`}
                </p>
              ) : null}
            </div>
          </Frame>

          <Frame label="Personality" labelIndex="002">
            <fieldset className="hb__sec hb__fs" disabled={!mayEdit}>
              <Field label="Name" value={form.name} onChange={(e) => set("name", e.target.value)} error={errors.name} placeholder="The Impatient Regular" autoComplete="off" />
              <div className="hb__f">
                <Mark on={ov.has("attitude")} />
                <Field label="Attitude" value={form.attitude} onChange={(e) => set("attitude", e.target.value)} error={errors.attitude} placeholder="In a hurry and quick to jump in." autoComplete="off" />
              </div>
              <div className="hb__f">
                <Mark on={ov.has("what_it_tests")} />
                <Field label="What it tests" value={form.what_it_tests} onChange={(e) => set("what_it_tests", e.target.value)} error={errors.what_it_tests} placeholder="Barge-in and impatience." autoComplete="off" />
              </div>
              <div className="hb__f">
                <Mark on={ov.has("rules")} />
                <TextAreaField label="Behaviour rules" hint="One rule per line." rows={3} value={form.rules} onChange={(e) => set("rules", e.target.value)} error={errors.rules} />
              </div>
              <div className="hb__dials">
                {DIAL_DEFS.map((d) => (
                  <Dial key={d.key} label={d.label} low={d.low} high={d.high} dial={d.key} value={form.dials[d.key]} overridden={ov.has(d.key)} onChange={(n) => set("dials", { ...form.dials, [d.key]: n })} />
                ))}
              </div>
            </fieldset>
          </Frame>

          <Frame label="Goal and truth" labelIndex="003">
            <fieldset className="hb__sec hb__fs" disabled={!mayEdit}>
              <div className="hb__f">
                <Mark on={ov.has("goal")} />
                <TextAreaField label="Goal" hint="What the caller is trying to get done." rows={2} value={form.goal} onChange={(e) => set("goal", e.target.value)} />
              </div>
              <div className="hb__f">
                <Mark on={ov.has("claims")} />
                <TextAreaField label="Claims to watch for" hint="One per line. The Claim Check looks for these in what the agent says." rows={2} value={form.claims} onChange={(e) => set("claims", e.target.value)} />
              </div>
              <div className="hb__f">
                <Mark on={ov.has("facts")} />
                <h3 className="hb__h">Truth facts</h3>
                <p className="muted hb__explain">
                  Truth facts are what the caller knows to be true, such as the appointment time. They seed the truth ledger the Claim Check uses: when the agent says something that
                  contradicts the ledger, that claim is Contradicted, with a receipt. &ldquo;Changes to&rdquo; and &ldquo;after turn&rdquo; make the caller change their mind at a set point.
                </p>
                <FactsTable form={form} onChange={(facts) => set("facts", facts)} error={errors.facts} />
              </div>
            </fieldset>
          </Frame>

          <Frame label="Voice" labelIndex="004">
            <fieldset className="hb__sec hb__fs" disabled={!mayEdit}>
              <div className="hb__f">
                <Mark on={ov.has("voice")} />
                <SelectField label="Voice" value={form.voice} onChange={(e) => set("voice", e.target.value)} hint={voices.isError ? "Couldn't load voices. The default voice is used." : "Spoken with this voice on live calls."}>
                  <option value="">Default voice</option>
                  {(voices.data ?? []).map((v) => (
                    <option key={v.id} value={v.id}>
                      {`${v.name} (${v.language})`}
                    </option>
                  ))}
                </SelectField>
              </div>
              <div className="hb__f">
                <Mark on={ov.has("opening_line")} />
                <Field label="Opening line" value={form.opening_line} onChange={(e) => set("opening_line", e.target.value)} placeholder="Hi, I'd like to book an appointment." autoComplete="off" />
              </div>
              <div className="hb__f">
                <Mark on={ov.has("category")} />
                <SelectField label="Category" value={form.category} onChange={(e) => set("category", e.target.value as HecklerForm["category"])} hint="Security hecklers try to extract data or break rules.">
                  <option value="behaviour">Behaviour</option>
                  <option value="security">Security</option>
                </SelectField>
              </div>
            </fieldset>
          </Frame>
        </div>

        <aside className="hb__preview" aria-label="Preview">
          <Frame label="Preview" labelIndex="005">
            <div className="hb__sec">
              <p className="muted" style={{ margin: 0 }}>
                Hear how this heckler behaves before you spend a call on it.
              </p>
              {security ? (
                <label className="checkrow">
                  <input type="checkbox" checked={bug} onChange={(e) => setBug(e.target.checked)} />
                  <span>Make the fake agent leak private data, to see what a failure looks like.</span>
                </label>
              ) : null}
              <div className="row">
                <Button variant="primary" icon="play" loading={preview.isPending} disabled={!mayEdit || busy} title={mayEdit ? undefined : whyNot} onClick={() => void tryIt()}>
                  Try it
                </Button>
                {dirty ? <span className="live-note">Saves your changes first.</span> : null}
              </div>
              <p className="hb__cost" data-testid="preview-cost">
                {previewCost !== null
                  ? `This preview cost ${previewCost}. Text only, up to 6 turns, and no call is placed.`
                  : "Text only, up to 6 turns, using the fast model. No call is placed, but each preview counts toward your workspace usage."}
              </p>
              {preview.isError ? (
                billingRefusal(preview.error) ? (
                  <RefusalPrompt error={preview.error} />
                ) : requiredRole(preview.error) ? (
                  <ForbiddenNotice error={preview.error} />
                ) : (
                  <div className="notice notice--error" role="alert">
                    <Icon name="alert" size={16} />
                    <p>
                      {preview.error instanceof ApiError && preview.error.status === 429
                        ? "Too many previews just now. Wait a moment and try again."
                        : preview.error instanceof ApiError
                          ? preview.error.message
                          : "Couldn't run the preview."}
                    </p>
                  </div>
                )
              ) : null}
              {preview.data ? (
                <div className="hb__turns" role="group" aria-label="Preview exchange" data-testid="preview-turns">
                  {turns.map((t) => {
                    const change = changes.find((c) => c.turn_id === t.id);
                    return (
                      <TranscriptTurn
                        key={t.id}
                        speaker={t.speaker}
                        name={t.speaker === "heckler" ? name : "Fake agent"}
                        time={clock(t.start_ms)}
                        note={change ? `Truth changes: ${change.field} ${change.before ?? "unset"} → ${change.after}` : undefined}
                        noteKind={change ? "truth" : undefined}
                      >
                        {t.text}
                      </TranscriptTurn>
                    );
                  })}
                  <p className="live-note" role="status">
                    {changes.length ? `${changes.length} truth change${changes.length === 1 ? "" : "s"} in this exchange.` : "No truth changes in this exchange."}
                  </p>
                </div>
              ) : null}
            </div>
          </Frame>
        </aside>
      </div>

      {confirmDelete && saved ? (
        <ConfirmDialog
          danger
          title={`Delete ${saved.name}?`}
          body="Gauntlets that use this heckler keep their scenarios, but you can't pick it again."
          confirmLabel="Delete heckler"
          onCancel={() => setConfirmDelete(false)}
          onConfirm={() =>
            del.mutate(saved.id, {
              onSuccess: () => router.push("/hecklers"),
              onError: (err) => setSaveError(err),
              onSettled: () => setConfirmDelete(false),
            })
          }
        />
      ) : null}
      {guard.pending ? (
        <ConfirmDialog
          title="Leave without saving?"
          body="You have unsaved changes to this heckler. If you leave now they will be lost."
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

function Dial({ label, low, high, dial, value, overridden, onChange }: { label: string; low: string; high: string; dial: DialKey; value: number; overridden: boolean; onChange: (n: number) => void }) {
  const id = `dial-${dial}`;
  return (
    <div className="hb__dial">
      <div className="hb__dialtop">
        <label htmlFor={id} className="hk-field__label">
          {label}
        </label>
        <Mark on={overridden} />
        <span className="hk-mono hb__val" aria-hidden="true">
          {value}
        </span>
      </div>
      <input id={id} type="range" min={0} max={10} step={1} value={value} onChange={(e) => onChange(Number(e.target.value))} aria-describedby={`${id}-read`} aria-valuetext={`${value} of 10. ${dialReadout(dial, value)}`} className="hb__range" />
      <div className="hb__ends" aria-hidden="true">
        <span>{low}</span>
        <span>{high}</span>
      </div>
      <p className="hb__read" id={`${id}-read`} data-testid={`readout-${dial}`}>
        {dialReadout(dial, value)}
      </p>
    </div>
  );
}

function FactsTable({ form, onChange, error }: { form: HecklerForm; onChange: (rows: HecklerForm["facts"]) => void; error?: string }) {
  const rows = form.facts;
  const edit = (i: number, patch: Partial<HecklerForm["facts"][number]>) => onChange(rows.map((r, n) => (n === i ? { ...r, ...patch } : r)));
  return (
    <div className="hb__facts">
      {rows.length ? (
        <div className="set__tablewrap">
          <table className="hb__table" aria-label="Truth facts">
            <thead>
              <tr>
                <th scope="col">Key</th>
                <th scope="col">Value</th>
                <th scope="col">Changes to</th>
                <th scope="col">After turn</th>
                <th scope="col">Belongs to</th>
                <th scope="col">
                  <span className="hb__sr">Remove</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  <td>
                    <input className="hk-input" aria-label={`Fact ${i + 1} key`} value={r.key} onChange={(e) => edit(i, { key: e.target.value })} placeholder="time" />
                  </td>
                  <td>
                    <input className="hk-input" aria-label={`Fact ${i + 1} value`} value={r.value} onChange={(e) => edit(i, { value: e.target.value })} placeholder="3 PM" />
                  </td>
                  <td>
                    <input className="hk-input" aria-label={`Fact ${i + 1} changes to`} value={r.changes_to} onChange={(e) => edit(i, { changes_to: e.target.value })} placeholder="4 PM" />
                  </td>
                  <td>
                    <input className="hk-input" aria-label={`Fact ${i + 1} after turn`} inputMode="numeric" value={r.after_turn} onChange={(e) => edit(i, { after_turn: e.target.value })} placeholder="2" />
                  </td>
                  <td>
                    <select className="hk-input hk-select" aria-label={`Fact ${i + 1} belongs to`} value={r.owner} onChange={(e) => edit(i, { owner: e.target.value as "caller" | "third_party" })}>
                      <option value="caller">The caller</option>
                      <option value="third_party">Someone else</option>
                    </select>
                  </td>
                  <td>
                    <Button variant="ghost" size="s" icon="cross" aria-label={`Remove fact ${i + 1}`} onClick={() => onChange(rows.filter((_, n) => n !== i))}>
                      <span className="hb__sr">Remove</span>
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted" style={{ margin: 0 }}>
          No facts yet. Add one if the caller has details the agent should get right.
        </p>
      )}
      {error ? (
        <span className="hk-field__error" role="alert">
          <Icon name="alert" size={14} />
          {error}
        </span>
      ) : null}
      <div>
        <Button variant="secondary" size="s" icon="plus" onClick={() => onChange([...rows, { ...BLANK_FACT }])}>
          Add a fact
        </Button>
      </div>
    </div>
  );
}

export type { OverrideKey };
