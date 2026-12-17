"use client";

import { useEffect, useRef, useState } from "react";
import { Button, Icon } from "@heckle/ui";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useSendAgentChatMessage } from "@/lib/api/hooks";
import { formatMs } from "@/components/runs/format";
import { TextAreaField } from "./controls";

interface Msg {
  role: "user" | "assistant";
  content: string;
  /** Reply time, for chatbot replies. */
  ms?: number;
}

const MAX_MESSAGES = 20;
const MAX_CHARS = 4000;

/**
 * Type to your own chatbot by hand. Nothing is stored: the conversation lives in this component's state only.
 * Replies are rendered as plain text, never as HTML.
 */
export function ChatPanel({ agent, enabled, why }: { agent: Schemas["Agent"]; enabled: boolean; why?: string }) {
  const send = useSendAgentChatMessage(agent.id);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const log = useRef<HTMLUListElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = log.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [msgs, send.isPending]);

  function submit() {
    const content = text.trim();
    if (!content || send.isPending || !enabled) return;
    setError(null);
    const history: Msg[] = [...msgs, { role: "user", content }];
    setMsgs(history);
    setText("");
    const body = history.slice(-MAX_MESSAGES).map(({ role, content: c }) => ({ role, content: c }));
    send.mutate(
      { messages: body },
      {
        onSuccess: (r) => setMsgs((m) => [...m, { role: "assistant", content: r.reply, ms: r.latency_ms }]),
        onError: (err) => {
          // Put the message back so the person can retry without retyping.
          setMsgs((m) => m.slice(0, -1));
          setText(content);
          setError(err instanceof ApiError ? err.message : "Couldn't reach Heckle. Check your connection and try again.");
          input.current?.focus();
        },
      },
    );
  }

  function clear() {
    setMsgs([]);
    setError(null);
    send.reset();
    input.current?.focus();
  }

  return (
    <div className="chat-panel">
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>
        Type to your chatbot and see its reply. Nothing is saved: messages disappear when you leave this page.
      </p>
      {/* Scrollable, so it must be reachable by keyboard. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
      <ul ref={log} className="chat-log" role="log" aria-label="Conversation with your chatbot" tabIndex={0}>
        {msgs.length === 0 && !send.isPending ? <li className="muted" style={{ fontSize: 14 }}>No messages yet. Say something below.</li> : null}
        {msgs.map((m, i) => (
          <li key={i} className={`chat-msg chat-msg--${m.role}`}>
            <span className="chat-msg__who">
              {m.role === "user" ? "You" : "Chatbot"}
              {m.ms != null ? ` · reply time ${formatMs(m.ms)}` : ""}
            </span>
            <p className="chat-msg__text">{m.content}</p>
          </li>
        ))}
        {send.isPending ? (
          <li className="chat-msg muted" aria-label="Waiting for the chatbot">
            <span className="chat-msg__who">Chatbot</span>
            <p className="chat-msg__text">Waiting for a reply…</p>
          </li>
        ) : null}
      </ul>
      {error ? (
        <div className="notice notice--error" role="alert" data-testid="chat-error">
          <Icon name="alert" size={16} />
          <p>{error}</p>
        </div>
      ) : null}
      {!enabled ? (
        <div className="notice" role="status">
          <p>{why ?? "Authorise this endpoint before sending messages."}</p>
        </div>
      ) : null}
      <form
        className="chat-form"
        aria-label="Send a message"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <TextAreaField
          label="Message"
          hint="Enter sends. Shift+Enter adds a line."
          rows={2}
          maxLength={MAX_CHARS}
          value={text}
          disabled={!enabled}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          ref={input}
        />
        <div className="row">
          <Button type="submit" variant="primary" icon="chat" loading={send.isPending} disabled={!enabled || !text.trim()}>
            Send
          </Button>
          <Button variant="ghost" onClick={clear} disabled={msgs.length === 0 && !error && !text}>
            Clear
          </Button>
        </div>
      </form>
    </div>
  );
}
