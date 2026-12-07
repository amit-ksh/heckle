import type { ImportTurn } from "@/lib/api/hooks";

export interface ParsedTranscript {
  turns: ImportTurn[];
  /** Why the text can't be imported yet; null when it can (or when there is nothing yet). */
  error: string | null;
}

const SPEAKER: Record<string, ImportTurn["speaker"]> = { agent: "agent", caller: "caller", customer: "caller", user: "caller", heckler: "caller" };
const LINE = /^\s*(agent|caller|customer|user)\s*:\s*(.*)$/i;
const NO_PREFIX = 'Start each turn with "Caller:" or "Agent:".';

/**
 * Reads a pasted transcript: either a JSON array of `{speaker, text, start_ms?}` turns, or plain text with
 * `Caller:` and `Agent:` prefixes (a line without a prefix continues the previous turn).
 */
export function parseTranscript(raw: string): ParsedTranscript {
  const text = raw.trim();
  if (!text) return { turns: [], error: null };
  if (text.startsWith("[") || text.startsWith("{")) return parseJson(text);
  return parseLines(text);
}

function parseJson(text: string): ParsedTranscript {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    return { turns: [], error: "That looks like JSON but doesn't parse. Check the brackets and quotes." };
  }
  const list = Array.isArray(data) ? data : (data as { transcript?: unknown } | null)?.transcript;
  if (!Array.isArray(list)) return { turns: [], error: "Expected a list of turns, each with a speaker and text." };
  const turns: ImportTurn[] = [];
  for (const [i, t] of list.entries()) {
    const o = t as { speaker?: unknown; text?: unknown; start_ms?: unknown } | null;
    const speaker = typeof o?.speaker === "string" ? SPEAKER[o.speaker.toLowerCase()] : undefined;
    if (!speaker || typeof o?.text !== "string" || !o.text.trim()) {
      return { turns: [], error: `Turn ${i + 1} needs a speaker (agent or caller) and some text.` };
    }
    turns.push({ speaker, text: o.text.trim(), ...(typeof o.start_ms === "number" ? { start_ms: o.start_ms } : {}) });
  }
  return { turns, error: turns.length ? null : "No turns found." };
}

function parseLines(text: string): ParsedTranscript {
  const turns: ImportTurn[] = [];
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const m = LINE.exec(line);
    if (m) {
      if (m[2].trim()) turns.push({ speaker: SPEAKER[m[1].toLowerCase()], text: m[2].trim() });
    } else if (turns.length) {
      turns[turns.length - 1].text += ` ${line.trim()}`;
    } else {
      return { turns: [], error: NO_PREFIX };
    }
  }
  return { turns, error: turns.length ? null : NO_PREFIX };
}
