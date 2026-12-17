"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, CallLoader, Eyebrow, Field, Frame, Icon, Verdict } from "@heckle/ui";
import { ApiError, type Schemas } from "@/lib/api/client";
import { ForbiddenNotice, requiredRole, usePermissions } from "@/lib/auth/permissions";
import { useAuthoriseAgent, useCreateAgent, useGetAgentTestCall, useTestAgentCall, useUpdateAgent } from "@/lib/api/hooks";
import { toE164 } from "@/lib/phone";
import { RefusalPrompt } from "@/components/billing/upgrade-prompt";
import { billingRefusal } from "@/lib/billing/refusal";
import { SelectField, TextAreaField } from "./controls";
import { ChatTargetFields, validUrl, type ChatFormat } from "./chat-target-fields";
import { GenerateGauntlet } from "./generate-gauntlet";
import "./agents.css";

type Kind = "owned" | "permission";
type Channel = "voice" | "chat";
const TERMINAL = ["done", "no_answer", "couldnt_connect", "timed_out", "cancelled", "interrupted_by_infra"];

/** Maps contract error codes to the field or notice they belong to. */
function codeMessage(e: unknown): { code: string; message: string } {
  if (e instanceof ApiError) return { code: e.code, message: e.message };
  return { code: "unknown", message: "Couldn't reach Heckle. Check your connection and try again." };
}

function Notice({ message, code }: { message: string; code?: string }) {
  return (
    <div className="notice notice--error" role="alert" data-error-code={code}>
      <Icon name="alert" size={16} />
      <p>{message}</p>
    </div>
  );
}

export function NewAgentFlow() {
  const create = useCreateAgent();
  const [agentId, setAgentId] = useState<string>("");
  const update = useUpdateAgent(agentId);
  const authorise = useAuthoriseAgent(agentId);
  const testCall = useTestAgentCall(agentId);
  const perms = usePermissions();
  const mayAuthorise = perms.can("admin");

  const [channel, setChannel] = useState<Channel>("voice");
  const chat = channel === "chat";
  const thing = chat ? "endpoint" : "number";

  // Step 1
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [description, setDescription] = useState("");
  const [prompt, setPrompt] = useState("");
  const [chatUrl, setChatUrl] = useState("");
  const [chatFormat, setChatFormat] = useState<ChatFormat>("openai");
  const [chatModel, setChatModel] = useState("");
  // Write-only: lives in form state until the agent is saved, then is cleared. Never shown again.
  const [authHeader, setAuthHeader] = useState("");
  const [keySaved, setKeySaved] = useState(false);
  const [errors, setErrors] = useState<{ name?: string; phone?: string; url?: string; description?: string }>({});
  const [step1Error, setStep1Error] = useState<{ code: string; message: string } | null>(null);
  // Step 2
  const [kind, setKind] = useState<Kind>("owned");
  const [grantor, setGrantor] = useState("");
  const [ack, setAck] = useState(false);
  const [authErrors, setAuthErrors] = useState<{ grantor?: string; ack?: string }>({});
  const [step2Error, setStep2Error] = useState<{ code: string; message: string } | null>(null);
  // Progress
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const step2 = useRef<HTMLDivElement>(null);
  const step3 = useRef<HTMLDivElement>(null);

  useEffect(() => {
    (step === 2 ? step2 : step === 3 ? step3 : null)?.current?.scrollIntoView?.({ block: "start", behavior: "smooth" });
  }, [step]);

  function validatePoint() {
    const next: typeof errors = {};
    if (!name.trim()) next.name = "Give the agent a name.";
    if (channel === "chat") {
      if (!chatUrl.trim()) next.url = "Enter the chatbot's endpoint URL.";
      else if (!validUrl(chatUrl.trim())) next.url = "Use a full URL that starts with https://, e.g. https://bot.example.com/chat.";
    } else if (!phone.trim()) next.phone = "Enter the agent's phone number.";
    else if (!toE164(phone)) next.phone = "Use international format: a + then the country code and number, e.g. +14155550142.";
    if (!description.trim()) next.description = "Say what the agent does so scenarios can be written for it.";
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  function submitPoint(e: React.FormEvent) {
    e.preventDefault();
    setStep1Error(null);
    if (!validatePoint()) return;
    const base = { name: name.trim(), description: description.trim(), prompt: prompt.trim() || null };
    const chatInput = (): Schemas["ChatTargetInput"] => ({
      url: chatUrl.trim(),
      format: chatFormat,
      model: chatModel.trim() || null,
      // Omitted when empty so a saved key is kept.
      ...(authHeader.trim() ? { auth_header: authHeader.trim() } : {}),
    });
    // The key is cleared from form state as soon as the request is sent, and the mutation's copy is dropped on success.
    const sent = () => {
      if (authHeader.trim()) setKeySaved(true);
      setAuthHeader("");
    };
    const done = (reset: () => void) => () => {
      reset();
      setStep((s) => (s === 1 ? 2 : s));
    };
    const fail = (err: unknown) => {
      const m = codeMessage(err);
      if (m.code === "blocked_number" || m.code === "validation_error") setErrors((p) => (channel === "chat" ? { ...p, url: m.message } : { ...p, phone: m.message }));
      setStep1Error(m);
      if (channel === "chat" && !agentId) setKeySaved(false);
    };
    const chatBody = channel === "chat";
    if (agentId) {
      update.mutate(chatBody ? { ...base, chat: chatInput() } : { ...base, phone_number: toE164(phone)!, phone_region: "US" }, { onSuccess: done(update.reset), onError: fail });
      if (chatBody) sent();
    } else {
      create.mutate(
        chatBody ? { ...base, channel: "chat", chat: chatInput(), language: "en" } : { ...base, channel: "voice", phone_number: toE164(phone)!, language: "en", phone_region: "US" },
        {
          onSuccess: (a) => {
            setAgentId(a.id);
            done(create.reset)();
          },
          onError: fail,
        },
      );
      if (chatBody) sent();
    }
  }

  function submitAuthorise(e: React.FormEvent) {
    e.preventDefault();
    setStep2Error(null);
    const next: typeof authErrors = {};
    if (kind === "permission" && !grantor.trim()) next.grantor = `Say who gave you permission to test this ${thing}.`;
    if (!ack) next.ack = chat ? "Confirm you are responsible for having the right to test this endpoint." : "Confirm you understand test calls are recorded.";
    setAuthErrors(next);
    if (Object.keys(next).length) return;
    authorise.mutate(
      { kind, attested: true, evidence: kind === "permission" ? grantor.trim() : null },
      { onSuccess: () => setStep(3), onError: (err) => setStep2Error(codeMessage(err)) },
    );
  }

  const pending1 = create.isPending || update.isPending;
  const locked2 = step < 2;
  const locked3 = step < 3;

  return (
    <div className="steps">
      <Frame className="step" ticks={false}>
        <div className="step__head">
          <Eyebrow index="001">Point</Eyebrow>
          {agentId ? <Badge tone="pass" icon="check">Saved</Badge> : null}
        </div>
        <form className="step__body" onSubmit={submitPoint} noValidate aria-label={chat ? "Point Heckle at your chatbot" : "Point Heckle at your agent"}>
          <fieldset className="group" disabled={!!agentId}>
            <legend>What do you want to test?</legend>
            <div className="kind-cards">
              <label className="choice kind-card">
                <input type="radio" name="channel" checked={!chat} onChange={() => setChannel("voice")} />
                <span className="choice__t">Voice agent</span>
                <span className="choice__d">Heckle phones it, like a customer would.</span>
              </label>
              <label className="choice kind-card">
                <input type="radio" name="channel" checked={chat} onChange={() => setChannel("chat")} />
                <span className="choice__t">Chatbot</span>
                <span className="choice__d">Heckle types to it over HTTPS. No phone number needed.</span>
              </label>
            </div>
            {agentId ? <span className="muted" style={{ fontSize: 14 }}>The type can&apos;t be changed after saving.</span> : null}
          </fieldset>
          <div className="grid-2">
            <Field label="Agent name" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} placeholder={chat ? "Clinic booking chatbot" : "Clinic booking line"} autoComplete="off" />
            {chat ? (
              <Field
                label="Endpoint URL"
                mono
                type="url"
                inputMode="url"
                value={chatUrl}
                onChange={(e) => setChatUrl(e.target.value)}
                error={errors.url}
                hint="Where Heckle sends messages. Private addresses are blocked."
                placeholder="https://bot.example.com/chat"
                autoComplete="off"
              />
            ) : (
              <Field
                label="Phone number"
                mono
                inputMode="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                error={errors.phone}
                hint="E.164 format, e.g. +14155550142. Emergency, premium-rate and short-code numbers are always blocked."
                placeholder="+14155550142"
                autoComplete="off"
              />
            )}
          </div>
          {chat ? (
            <ChatTargetFields
              format={chatFormat}
              onFormat={setChatFormat}
              model={chatModel}
              onModel={setChatModel}
              authHeader={authHeader}
              onAuthHeader={setAuthHeader}
              keySaved={keySaved}
            />
          ) : null}
          <TextAreaField label="What the agent does" value={description} onChange={(e) => setDescription(e.target.value)} error={errors.description} rows={3} placeholder={chat ? "Answers questions and books appointments for a dental clinic." : "Books appointments for a dental clinic."} />
          <div className="grid-2">
            <SelectField label="Language" value="en" disabled hint="English only for now. More languages are coming." onChange={() => {}}>
              <option value="en">English</option>
            </SelectField>
          </div>
          <TextAreaField label="Agent prompt (optional)" value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={4} hint="Paste the system prompt if you have it. It sharpens the scenarios and the claim check." />
          {billingRefusal(create.error ?? update.error) ? <RefusalPrompt error={create.error ?? update.error} /> : step1Error && step1Error.code !== "validation_error" ? <Notice message={step1Error.message} code={step1Error.code} /> : null}
          <div className="row">
            <Button type="submit" variant="primary" arrow loading={pending1}>
              {agentId ? "Save and continue" : "Continue"}
            </Button>
            <Button as={Link} href="/agents" variant="ghost">
              Cancel
            </Button>
          </div>
        </form>
      </Frame>

      <div ref={step2}>
        <Frame className={`step${locked2 ? " is-locked" : ""}`} ticks={false}>
          <div className="step__head">
            <Eyebrow index="002">Authorise</Eyebrow>
            {step >= 3 ? <Badge tone="pass" icon="check">Authorised</Badge> : null}
          </div>
          {locked2 ? (
            <p className="muted" style={{ margin: "var(--space-3) 0 0" }}>Finish step 001 first.</p>
          ) : (
            <form className="step__body" onSubmit={submitAuthorise} noValidate aria-label="Authorise test calls">
              <p className="lede">{chat ? "Heckle only sends messages to endpoints you own or have permission to test." : "Heckle only calls numbers you own or have permission to test."}</p>
              <fieldset className="group">
                <legend>{`Who may authorise this ${thing}?`}</legend>
                <label className="choice">
                  <input type="radio" name="kind" checked={kind === "owned"} onChange={() => setKind("owned")} />
                    <span className="choice__t">{`I own this ${thing}`}</span>
                    <span className="choice__d">It is mine, or my company&apos;s.</span>
                </label>
                <label className="choice">
                  <input type="radio" name="kind" checked={kind === "permission"} onChange={() => setKind("permission")} />
                    <span className="choice__t">I have the owner&apos;s written permission</span>
                    <span className="choice__d">Someone else owns it and agreed in writing.</span>
                </label>
              </fieldset>
              {kind === "permission" ? (
                <Field label="Who granted permission?" value={grantor} onChange={(e) => setGrantor(e.target.value)} error={authErrors.grantor} placeholder="Name and role, e.g. Sam Rivera, Head of Support" autoComplete="off" />
              ) : null}
              <div>
                <label className="checkrow">
                  <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} aria-describedby={authErrors.ack ? "ack-err" : undefined} />
                  <span>
                    {chat
                      ? "I understand test conversations are stored and transcribed, and that I am responsible for having the right to test this endpoint."
                      : "I understand test calls are recorded and transcribed, and that I am responsible for having the right to test this number."}
                  </span>
                </label>
                {authErrors.ack ? (
                  <span className="hk-field__error" id="ack-err" role="alert" style={{ marginTop: "var(--space-2)" }}>
                    <Icon name="alert" size={14} />
                    {authErrors.ack}
                  </span>
                ) : null}
              </div>
              {!mayAuthorise ? (
                <div className="notice" role="status" data-testid="ask-admin">
                  <p>
                    <b>Ask an admin.</b> {`Only admins can authorise ${chat ? "an endpoint for test messages" : "a number for test calls"}.`}
                  </p>
                </div>
              ) : null}
              {billingRefusal(authorise.error) ? <RefusalPrompt error={authorise.error} /> : requiredRole(authorise.error) ? <ForbiddenNotice error={authorise.error} /> : step2Error ? <Notice message={step2Error.message} code={step2Error.code} /> : null}
              <div className="row">
                <Button type="submit" variant="primary" arrow loading={authorise.isPending} disabled={!mayAuthorise} title={mayAuthorise ? undefined : perms.why("admin")}>
                  {step >= 3 ? "Update authorisation" : "Authorise"}
                </Button>
              </div>
            </form>
          )}
        </Frame>
      </div>

      <div ref={step3}>
        <Frame className={`step${locked3 ? " is-locked" : ""}`} ticks={false}>
          <div className="step__head">
            <Eyebrow index="003">{chat ? "Test message" : "Test call"}</Eyebrow>
          </div>
          {locked3 ? (
            <p className="muted" style={{ margin: "var(--space-3) 0 0" }}>{`Authorise the ${thing} first.`}</p>
          ) : (
            <TestCallStep agentId={agentId} phone={toE164(phone) ?? phone} chat={chat} testCall={testCall} />
          )}
        </Frame>
      </div>
    </div>
  );
}

function TestCallStep({ agentId, phone, chat, testCall }: { agentId: string; phone: string; chat: boolean; testCall: ReturnType<typeof useTestAgentCall> }) {
  const callId = testCall.data?.id;
  // The POST only starts the call; the GET reports whether it was answered.
  const call = useGetAgentTestCall(agentId, callId);
  const status = call.data?.status;
  const finished = !!status && TERMINAL.includes(status);

  const calling = testCall.isPending || (!!callId && !finished && !call.isError);
  const answered = status === "done" && call.data?.answered !== false;

  return (
    <div className="step__body">
      <p className="lede">
        {chat
          ? "One message to check that the chatbot replies. A chatbot we can't reach is never counted as an agent failure."
          : "One short call to check that the agent picks up. A call that doesn't connect is never counted as an agent failure."}
      </p>
      {calling ? (
        chat ? (
          <p className="muted" role="status">Sending a message…</p>
        ) : (
          <CallLoader number={phone} label="Calling" />
        )
      ) : finished ? (
        <div className="result" data-testid="test-call-result">
          <Verdict outcome={answered ? "pass" : status === "no_answer" ? "no-answer" : "couldnt-connect"} size="l" animate>
            {answered ? (chat ? "Replied" : "Answered") : status === "no_answer" ? "Not answered" : "Couldn't connect"}
          </Verdict>
          <p className="muted" style={{ margin: 0 }}>
            {answered
              ? chat
                ? "The chatbot replied. You can generate a gauntlet now."
                : "The agent picked up. You can generate a gauntlet now."
              : chat
                ? "No readable reply came back, so there is nothing to judge yet. That is a connection problem, not an agent failure."
                : "Nobody picked up, so there is nothing to judge yet. That is a connection problem, not an agent failure."}
          </p>
        </div>
      ) : null}
      {testCall.isError ? <Notice message={codeMessage(testCall.error).message} code={codeMessage(testCall.error).code} /> : null}
      {call.isError ? <Notice message={chat ? "Couldn't read the test result. Try again." : "Couldn't read the call result. Try the test call again."} /> : null}
      {!calling ? (
        <div className="row">
          <Button variant={finished && answered ? "secondary" : "primary"} icon={chat ? "chat" : "phone"} onClick={() => testCall.mutate({ budget_cents: 100, max_call_duration_ms: 30000 })}>
            {chat ? (finished || testCall.isError ? "Send again" : "Send a test message") : finished || testCall.isError ? "Call again" : "Make a test call"}
          </Button>
        </div>
      ) : null}
      {finished && answered ? <GenerateGauntlet agentId={agentId} /> : null}
      {finished && !answered ? <GenerateGauntlet agentId={agentId} variant="secondary" label="Generate a gauntlet anyway" /> : null}
    </div>
  );
}
