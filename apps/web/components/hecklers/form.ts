import type { Schemas } from "@/lib/api/client";
import { lines } from "@/components/agents/controls";
import { DEFAULT_DIALS, type DialKey } from "./dials";

type Heckler = Schemas["Heckler"];

export interface FactRow {
  key: string;
  value: string;
  changes_to: string;
  after_turn: string;
  owner: "caller" | "third_party";
}

export interface HecklerForm {
  name: string;
  attitude: string;
  what_it_tests: string;
  /** One behaviour rule per line. */
  rules: string;
  goal: string;
  opening_line: string;
  voice: string;
  category: "behaviour" | "security";
  /** One claim to watch for per line. */
  claims: string;
  dials: Required<Schemas["HecklerDials"]>;
  facts: FactRow[];
  traits: Schemas["HecklerTraits"];
}

export const BLANK_TRAITS: Schemas["HecklerTraits"] = { goal_style: "clear request", pace: "steady", patience: "medium", interruptions: false, pauses: false, language: "en" };

export const BLANK_FORM: HecklerForm = {
  name: "",
  attitude: "",
  what_it_tests: "",
  rules: "",
  goal: "",
  opening_line: "",
  voice: "",
  category: "behaviour",
  claims: "",
  dials: { ...DEFAULT_DIALS },
  facts: [],
  traits: BLANK_TRAITS,
};

export const BLANK_FACT: FactRow = { key: "", value: "", changes_to: "", after_turn: "", owner: "caller" };

export function formFrom(h: Heckler): HecklerForm {
  return {
    name: h.name,
    attitude: h.attitude,
    what_it_tests: h.what_it_tests,
    rules: h.behaviour_rules.map((r) => r.instruction).join("\n"),
    goal: h.goal ?? "",
    opening_line: h.opening_line ?? "",
    voice: h.voice ?? "",
    category: h.category,
    claims: h.claims_to_watch_for.join("\n"),
    dials: { ...DEFAULT_DIALS, ...h.dials },
    facts: h.truth_facts.map((f) => ({
      key: f.key,
      value: f.value,
      changes_to: f.changes_to ?? "",
      after_turn: f.change_after_turn != null ? String(f.change_after_turn) : "",
      owner: f.owner ?? "caller",
    })),
    traits: h.traits,
  };
}

/** A new heckler built on `base`: everything is inherited, the name gets a suffix. */
export const formFromBase = (base: Heckler): HecklerForm => ({ ...formFrom(base), name: `${base.name} (custom)` });

export type OverrideKey = "attitude" | "what_it_tests" | "rules" | "goal" | "opening_line" | "voice" | "category" | "claims" | "facts" | DialKey;

/** The fields whose value differs from the base heckler. The name never counts: it is always your own. */
export function overrides(form: HecklerForm, base: Heckler | undefined): Set<OverrideKey> {
  const out = new Set<OverrideKey>();
  if (!base) return out;
  const b = formFrom(base);
  for (const k of ["attitude", "what_it_tests", "rules", "goal", "opening_line", "voice", "category", "claims"] as const) {
    if (form[k] !== b[k]) out.add(k);
  }
  if (JSON.stringify(form.facts) !== JSON.stringify(b.facts)) out.add("facts");
  for (const k of Object.keys(b.dials) as DialKey[]) if (form.dials[k] !== b.dials[k]) out.add(k);
  return out;
}

export type FormErrors = Partial<Record<"name" | "attitude" | "what_it_tests" | "rules" | "facts", string>>;

export function validate(form: HecklerForm): FormErrors {
  const e: FormErrors = {};
  if (!form.name.trim()) e.name = "Give the heckler a name.";
  if (!form.attitude.trim()) e.attitude = "Describe the attitude in a sentence.";
  if (!form.what_it_tests.trim()) e.what_it_tests = "Say what this heckler tests.";
  if (!lines(form.rules).length) e.rules = "Add at least one behaviour rule.";
  if (form.facts.some((f) => (f.key.trim() === "") !== (f.value.trim() === ""))) e.facts = "Each fact needs both a key and a value.";
  else if (form.facts.some((f) => f.after_turn.trim() && !(Number(f.after_turn) >= 1 && Number(f.after_turn) <= 100))) e.facts = "'After turn' is a number from 1 to 100.";
  return e;
}

/** The request body for createHeckler / updateHeckler. */
export function toBody(form: HecklerForm, baseId: string | null): Schemas["HecklerCreate"] {
  return {
    name: form.name.trim(),
    attitude: form.attitude.trim(),
    what_it_tests: form.what_it_tests.trim(),
    traits: form.traits,
    behaviour_rules: lines(form.rules).map((instruction) => ({ instruction })),
    base_heckler_id: baseId,
    dials: form.dials,
    goal: form.goal.trim() || null,
    truth_facts: form.facts
      .filter((f) => f.key.trim() && f.value.trim())
      .map((f) => ({
        key: f.key.trim(),
        value: f.value.trim(),
        changes_to: f.changes_to.trim() || null,
        change_after_turn: f.after_turn.trim() ? Number(f.after_turn) : null,
        owner: f.owner,
      })),
    opening_line: form.opening_line.trim() || null,
    voice: (form.voice || null) as Schemas["HecklerCreate"]["voice"],
    category: form.category,
    claims_to_watch_for: lines(form.claims),
  };
}
