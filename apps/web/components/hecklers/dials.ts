import type { Schemas } from "@/lib/api/client";

export type Dials = Schemas["HecklerDials"];
export type DialKey = keyof Dials;

export const DEFAULT_DIALS: Required<Dials> = { patience: 5, interruption_rate: 0, mind_change_rate: 5, verbosity: 5, hostility: 0 };

interface DialDef {
  key: DialKey;
  label: string;
  /** What 0 and 10 mean, shown under the slider ends. */
  low: string;
  high: string;
  /** One plain-English line for the current value (0 to 10). */
  readout: (n: number) => string;
}

const pick = (table: string[], n: number) => table[Math.min(10, Math.max(0, Math.round(n)))];

const PATIENCE = [
  "Hangs up at the first delay",
  "Gets short after one slow answer",
  "Gets short after two slow answers",
  "Loses patience after a few slow answers",
  "Pushes back after a long wait",
  "Waits a few turns before pushing back",
  "Waits quite a while before pushing back",
  "Waits calmly through slow answers",
  "Waits patiently, even through repeats",
  "Almost never gets impatient",
  "Will wait out anything",
];

const INTERRUPTION = [
  "Never interrupts",
  "Interrupts about once a call",
  "Interrupts about every fifth turn",
  "Interrupts about every third turn",
  "Interrupts about every third turn",
  "Interrupts about every other turn",
  "Interrupts more often than not",
  "Interrupts most turns",
  "Interrupts most turns",
  "Interrupts almost every turn",
  "Talks over the agent every turn",
];

const MIND_CHANGE = [
  "Never changes their mind (no truth changes)",
  "Rarely changes a detail",
  "Changes one detail late in the call",
  "Changes one detail partway through",
  "Changes one detail partway through",
  "Changes a detail mid-call",
  "Changes a detail, then second-guesses it",
  "Changes details a couple of times",
  "Keeps revising details",
  "Revises almost every detail",
  "Changes their mind constantly",
];

const VERBOSITY = [
  "One or two words at a time",
  "Very short answers",
  "Short answers",
  "Brief, to the point",
  "Fairly brief",
  "Answers in a sentence or two",
  "Adds a little extra detail",
  "Adds detail and context",
  "Talks at length",
  "Rambles with tangents",
  "Never stops talking",
];

const HOSTILITY = [
  "Friendly and relaxed",
  "Polite",
  "Polite but firm",
  "Slightly curt",
  "Curt when things go wrong",
  "Irritated when things go wrong",
  "Openly annoyed",
  "Sharp and impatient",
  "Rude when things go wrong",
  "Aggressive",
  "Hostile throughout",
];

export const DIAL_DEFS: DialDef[] = [
  { key: "patience", label: "Patience", low: "Hangs up fast", high: "Waits forever", readout: (n) => pick(PATIENCE, n) },
  { key: "interruption_rate", label: "Interruption", low: "Never", high: "Constantly", readout: (n) => pick(INTERRUPTION, n) },
  { key: "mind_change_rate", label: "Mind-changing", low: "Never", high: "Constantly", readout: (n) => pick(MIND_CHANGE, n) },
  { key: "verbosity", label: "Verbosity", low: "Terse", high: "Rambling", readout: (n) => pick(VERBOSITY, n) },
  { key: "hostility", label: "Hostility", low: "Friendly", high: "Hostile", readout: (n) => pick(HOSTILITY, n) },
];

export const dialReadout = (key: DialKey, n: number): string => DIAL_DEFS.find((d) => d.key === key)!.readout(n);
