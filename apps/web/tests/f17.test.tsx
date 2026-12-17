import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { API_URL } from "@/lib/api/client";
import { server } from "@/lib/mocks/server";
import * as fx from "@/lib/mocks/fixtures";
import { NewAgentFlow } from "@/components/agents/new-agent-flow";
import { AgentDetail } from "@/components/agents/agent-detail";
import { AgentsList } from "@/components/agents/agents-list";
import { RunView } from "@/components/runs/run-view";
import { CallDetail } from "@/components/calls/call-detail";
import { agentTarget, chatExample, hostOf } from "@/lib/chat";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
}));

function wrap(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

beforeEach(() => window.localStorage.clear());

describe("chat helpers", () => {
  it("shows the host, never the path, for a chatbot", () => {
    expect(hostOf("https://bot.example.com/chat?token=abc")).toBe("bot.example.com");
    expect(agentTarget(fx.CHAT_AGENT)).toBe("bot.example.com");
    expect(agentTarget(fx.AGENT)).toBe("+14155550142");
  });

  it("shows the request and expected reply for each format", () => {
    expect(chatExample("openai", "")).toContain('"model": "default"');
    expect(chatExample("openai", "gpt-x")).toContain('"model": "gpt-x"');
    expect(chatExample("simple", "")).toContain('"reply"');
  });
});

describe("new agent flow, chatbot", () => {
  it("offers voice or chatbot first, with voice selected", () => {
    wrap(<NewAgentFlow />);
    expect(screen.getByRole("radio", { name: /Voice agent/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /Chatbot/ })).not.toBeChecked();
    expect(screen.getByLabelText(/^Phone number/)).toBeInTheDocument();
  });

  it("creates a chatbot without a phone number, and clears the key from the form", async () => {
    let sent: Record<string, unknown> | null = null;
    server.use(
      http.post(`${API_URL}/agents`, async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...fx.CHAT_AGENT, id: fx.fixtureId("agt", 60), authorisation: null }, { status: 201 });
      }),
    );
    wrap(<NewAgentFlow />);
    fireEvent.click(screen.getByRole("radio", { name: /Chatbot/ }));
    expect(screen.queryByLabelText(/^Phone number/)).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^Agent name/), { target: { value: "Support bot" } });
    fireEvent.change(screen.getByLabelText(/^Endpoint URL/), { target: { value: "https://bot.example.com/chat" } });
    fireEvent.change(screen.getByLabelText(/^What the agent does/), { target: { value: "Answers support questions." } });
    const key = screen.getByLabelText(/^Authorization header/) as HTMLInputElement;
    expect(key.type).toBe("password");
    fireEvent.change(key, { target: { value: "Bearer secret-value" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => expect(sent).not.toBeNull());
    expect(sent).toMatchObject({ channel: "chat", chat: { url: "https://bot.example.com/chat", format: "openai", auth_header: "Bearer secret-value" } });
    expect(sent).not.toHaveProperty("phone_number");
    await screen.findByText("Saved");
    expect((screen.getByLabelText(/^Authorization header/) as HTMLInputElement).value).toBe("");
    expect(screen.getByText(/Key saved/)).toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain("secret-value");
    expect(JSON.stringify(window.localStorage)).not.toContain("secret-value");
    // The attestation step talks about the endpoint, not a number.
    expect(screen.getByText("Who may authorise this endpoint?")).toBeInTheDocument();
  });

  it("validates the endpoint URL inline", async () => {
    wrap(<NewAgentFlow />);
    fireEvent.click(screen.getByRole("radio", { name: /Chatbot/ }));
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Enter the chatbot's endpoint URL.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^Endpoint URL/), { target: { value: "not a url" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText(/Use a full URL/)).toBeInTheDocument();
  });
});

describe("agent list and detail, chatbot", () => {
  it("labels each agent's channel and shows the host for a chatbot", async () => {
    wrap(<AgentsList />);
    expect(await screen.findByText("bot.example.com")).toBeInTheDocument();
    expect(screen.getByText("+14155550142")).toBeInTheDocument();
    expect(screen.getByText("Chatbot")).toBeInTheDocument();
    expect(screen.getByText("Voice")).toBeInTheDocument();
  });

  it("does not show a chat panel on a voice agent", async () => {
    wrap(<AgentDetail id={fx.AGENT_ID} />);
    await screen.findByRole("heading", { name: "Clinic booking line" });
    expect(screen.queryByRole("log")).not.toBeInTheDocument();
  });

  it("types to the chatbot, shows reply and time as plain text, and clears", async () => {
    server.use(
      http.post(`${API_URL}/agents/${fx.CHAT_AGENT_ID}/chat-message`, () => HttpResponse.json({ reply: "<b>Hello</b> there", latency_ms: 1200 })),
    );
    wrap(<AgentDetail id={fx.CHAT_AGENT_ID} />);
    const box = await screen.findByLabelText("Message");
    expect(screen.getByRole("log", { name: /Conversation/ })).toBeInTheDocument();
    expect(screen.getByText(/No messages yet/)).toBeInTheDocument();
    fireEvent.change(box, { target: { value: "Hi" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(await screen.findByText("<b>Hello</b> there")).toBeInTheDocument();
    expect(document.querySelector(".chat-msg__text b")).toBeNull();
    expect(screen.getByText(/reply time 1\.2 s/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.queryByText("<b>Hello</b> there")).not.toBeInTheDocument();
  });

  it("Shift+Enter does not send", async () => {
    let calls = 0;
    server.use(http.post(`${API_URL}/agents/${fx.CHAT_AGENT_ID}/chat-message`, () => { calls += 1; return HttpResponse.json({ reply: "x", latency_ms: 1 }); }));
    wrap(<AgentDetail id={fx.CHAT_AGENT_ID} />);
    const box = await screen.findByLabelText("Message");
    fireEvent.change(box, { target: { value: "Hi" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    await new Promise((r) => setTimeout(r, 50));
    expect(calls).toBe(0);
  });

  it("shows a plain error and keeps the message when the chatbot fails", async () => {
    wrap(<AgentDetail id={fx.CHAT_AGENT_ID} />);
    const box = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "/fail" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(await screen.findByTestId("chat-error")).toHaveTextContent(/Couldn't connect to the chatbot/);
    expect(box.value).toBe("/fail");
  });

  it("never asks for the saved key back: settings say a key is saved", async () => {
    wrap(<AgentDetail id={fx.CHAT_AGENT_ID} />);
    const key = (await screen.findByLabelText(/^Authorization header/)) as HTMLInputElement;
    expect(key.value).toBe("");
    expect(screen.getByText(/Key saved/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove saved key" })).toBeInTheDocument();
  });

  it("sends null to remove the key, and omits it to keep it", async () => {
    const bodies: Record<string, unknown>[] = [];
    server.use(
      http.patch(`${API_URL}/agents/${fx.CHAT_AGENT_ID}`, async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json(fx.CHAT_AGENT);
      }),
    );
    wrap(<AgentDetail id={fx.CHAT_AGENT_ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Save chatbot settings" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect((bodies[0].chat as Record<string, unknown>)).not.toHaveProperty("auth_header");
    fireEvent.click(screen.getByRole("button", { name: "Remove saved key" }));
    fireEvent.click(screen.getByRole("button", { name: "Save chatbot settings" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect((bodies[1].chat as Record<string, unknown>).auth_header).toBeNull();
  });
});

describe("chat run, chatbot", () => {
  it("says conversation and reply time, with no audio", async () => {
    wrap(<RunView id={fx.CHAT_RUN_ID} />);
    expect(await screen.findByRole("heading", { name: "Conversations" })).toBeInTheDocument();
    expect(screen.getByText("Reply time p50")).toBeInTheDocument();
    expect(screen.getByText(/1 conversation/)).toBeInTheDocument();
  });

  it("hides the audio tab and seek buttons on a chat conversation", async () => {
    wrap(<CallDetail callId={fx.CHAT_CALL_ID} />);
    expect(await screen.findByRole("region", { name: /Conversation:/ })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Audio" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Transcript" }));
    expect((await screen.findAllByText("Chatbot", { selector: ".hk-turn__who" })).length).toBe(2);
    expect(screen.queryByRole("button", { name: /Seek audio/ })).not.toBeInTheDocument();
  });
});
