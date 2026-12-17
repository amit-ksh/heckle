"use client";

import { useState } from "react";
import { Button } from "@heckle/ui";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useUpdateAgent } from "@/lib/api/hooks";
import { hostOf } from "@/lib/chat";
import { Field } from "@heckle/ui";
import { ChatTargetFields, validUrl, type ChatFormat } from "./chat-target-fields";

/** Edit a chatbot's endpoint, format, model or key. The key is write-only: the server only says whether one is saved. */
export function ChatSettings({ agent }: { agent: Schemas["Agent"] }) {
  const chat = agent.chat!;
  const update = useUpdateAgent(agent.id);
  const [url, setUrl] = useState(chat.url);
  const [format, setFormat] = useState<ChatFormat>(chat.format);
  const [model, setModel] = useState(chat.model ?? "");
  const [authHeader, setAuthHeader] = useState("");
  const [removeKey, setRemoveKey] = useState(false);
  const [urlError, setUrlError] = useState<string>();
  const [saved, setSaved] = useState(false);

  const originChanged = (() => {
    try {
      return new URL(url.trim()).origin !== new URL(chat.url).origin;
    } catch {
      return false;
    }
  })();
  const keySaved = chat.has_auth && !removeKey;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setSaved(false);
    if (!validUrl(url.trim())) {
      setUrlError("Use a full URL that starts with https://, e.g. https://bot.example.com/chat.");
      return;
    }
    setUrlError(undefined);
    const typed = authHeader.trim();
    update.mutate(
      {
        chat: {
          url: url.trim(),
          format,
          model: model.trim() || null,
          // Omitted keeps the saved key; null removes it.
          ...(typed ? { auth_header: typed } : removeKey ? { auth_header: null } : {}),
        },
      },
      {
        onSuccess: () => {
          setSaved(true);
          setRemoveKey(false);
          update.reset();
        },
        onError: (err) => {
          if (err instanceof ApiError && err.code === "validation_error") setUrlError(err.message);
        },
      },
    );
    // Cleared as soon as it is sent.
    setAuthHeader("");
  }

  return (
    <form className="stack" aria-label="Chatbot settings" onSubmit={submit} noValidate>
      <Field label="Endpoint URL" mono type="url" value={url} onChange={(e) => setUrl(e.target.value)} error={urlError} autoComplete="off" />
      {originChanged ? (
        <p className="live-note" role="status">
          This is a different host from {hostOf(chat.url)}. The saved key is removed unless you enter a new one, and the endpoint needs authorising again.
        </p>
      ) : null}
      <ChatTargetFields
        format={format}
        onFormat={setFormat}
        model={model}
        onModel={setModel}
        authHeader={authHeader}
        onAuthHeader={setAuthHeader}
        keySaved={keySaved && !originChanged}
        onRemoveKey={() => setRemoveKey(true)}
        keyRemoved={removeKey}
      />
      {update.isError && !urlError ? (
        <p className="hk-field__error" role="alert">
          {update.error instanceof ApiError ? update.error.message : "Couldn't save the settings."}
        </p>
      ) : null}
      {saved ? (
        <p className="live-note" role="status">
          Saved.
        </p>
      ) : null}
      <div className="row">
        <Button type="submit" variant="secondary" loading={update.isPending}>
          Save chatbot settings
        </Button>
      </div>
    </form>
  );
}
