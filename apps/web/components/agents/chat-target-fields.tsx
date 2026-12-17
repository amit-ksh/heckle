"use client";

import { useState } from "react";
import { Button, Field } from "@heckle/ui";
import { chatExample } from "@/lib/chat";
import { SelectField } from "./controls";

export type ChatFormat = "openai" | "simple";

export function validUrl(v: string): boolean {
  try {
    const u = new URL(v);
    return u.protocol === "https:" || u.protocol === "http:";
  } catch {
    return false;
  }
}

export function ChatTargetFields(props: {
  format: ChatFormat;
  onFormat: (f: ChatFormat) => void;
  model: string;
  onModel: (m: string) => void;
  authHeader: string;
  onAuthHeader: (v: string) => void;
  keySaved: boolean;
  /** Edit screen only: lets the person remove the saved key. */
  onRemoveKey?: () => void;
  keyRemoved?: boolean;
}) {
  const { format, model, authHeader, keySaved } = props;
  const example = chatExample(format, model.trim());
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(example);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      setCopied(false);
    }
  }
  return (
    <>
      <div className="grid-2">
        <SelectField label="Format" value={format} onChange={(e) => props.onFormat(e.target.value as ChatFormat)}>
          <option value="openai">OpenAI-compatible</option>
          <option value="simple">Simple JSON</option>
        </SelectField>
        <Field label="Model (optional)" value={model} onChange={(e) => props.onModel(e.target.value)} hint="Sent as the model name. Leave empty to send “default”." placeholder="gpt-4o-mini" autoComplete="off" />
      </div>
      <Field
        label="Authorization header (optional)"
        type="password"
        mono
        value={authHeader}
        onChange={(e) => props.onAuthHeader(e.target.value)}
        hint={
          keySaved
            ? "Key saved. Type a new value to replace it. It is stored encrypted and never shown again."
            : "The full value, e.g. Bearer sk-... It is stored encrypted and never shown again."
        }
        placeholder={keySaved ? "Key saved" : "Bearer sk-..."}
        autoComplete="off"
        spellCheck={false}
      />
      {props.onRemoveKey && keySaved ? (
        <div className="row">
          <Button size="s" variant="secondary" onClick={props.onRemoveKey}>
            Remove saved key
          </Button>
        </div>
      ) : null}
      {props.keyRemoved ? <p className="live-note" role="status">The saved key will be removed when you save.</p> : null}
      <div className="stack" style={{ gap: "var(--space-2)" }}>
        <span className="hk-field__label">What Heckle sends and expects</span>
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
        <pre className="code-block" tabIndex={0} aria-label="Example request and reply">{example}</pre>
        <div className="row">
          <Button size="s" variant="secondary" onClick={() => void copy()}>
            {copied ? "Copied" : "Copy example"}
          </Button>
        </div>
      </div>
    </>
  );
}
