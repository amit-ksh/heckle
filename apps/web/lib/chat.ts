import type { Schemas } from "@/lib/api/client";

export type Channel = Schemas["Agent"]["channel"];

/** The host of a chatbot endpoint, e.g. "bot.example.com". Never the path or query: those can carry ids. */
export function hostOf(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

/** What identifies an agent on screen: the phone number for voice, the endpoint's host for a chatbot. */
export function agentTarget(a: Pick<Schemas["Agent"], "channel" | "phone_number" | "chat">): string {
  if (a.channel === "chat") return a.chat ? hostOf(a.chat.url) : "Chatbot";
  return a.phone_number ?? "";
}

/** The exact request Heckle sends and the reply it expects, shown as a copyable example. */
export function chatExample(format: "openai" | "simple", model: string): string {
  if (format === "simple") {
    return [
      "POST <your endpoint>",
      '{ "session_id": "...", "message": "Hi, I\'d like to book a visit.", "messages": [ { "role": "user", "content": "Hi, I\'d like to book a visit." } ] }',
      "",
      "Reply, as JSON:",
      '{ "reply": "Sure. What day suits you?" }',
      "(Heckle also reads message, response, text or output.)",
    ].join("\n");
  }
  return [
    "POST <your endpoint>",
    `{ "model": "${model || "default"}", "stream": false, "messages": [ { "role": "user", "content": "Hi, I'd like to book a visit." } ] }`,
    "",
    "Reply, as JSON:",
    '{ "choices": [ { "message": { "content": "Sure. What day suits you?" } } ] }',
  ].join("\n");
}
