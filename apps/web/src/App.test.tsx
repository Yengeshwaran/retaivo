// @vitest-environment jsdom

import { act } from "react";
import { createRoot, Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

interface TestVoiceEvent {
  id: string;
  ts: string;
  session_id: string;
  type: string;
  data: Record<string, unknown>;
}

interface MockResponse {
  ok: boolean;
  json: () => Promise<unknown>;
}

class MockEventSource {
  static instances: MockEventSource[] = [];

  readonly listeners = new Map<string, Array<(event: MessageEvent<string>) => void>>();
  closed = false;

  constructor(readonly url: string) {
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    const listeners = this.listeners.get(type) ?? [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    const listeners = this.listeners.get(type) ?? [];
    this.listeners.set(
      type,
      listeners.filter((registered) => registered !== listener),
    );
  }

  close() {
    this.closed = true;
  }

  emit(event: TestVoiceEvent) {
    const message = { data: JSON.stringify(event) } as MessageEvent<string>;
    this.listeners.get(event.type)?.forEach((listener) => listener(message));
  }

  reconnect() {
    this.listeners.get("open")?.forEach((listener) => listener({} as MessageEvent<string>));
  }
}

let textResponseQueue: Array<Promise<MockResponse>> = [];
let generatedUtteranceId = 0;

const fetchMock = vi.fn(
  async (_input: RequestInfo | URL, _init?: RequestInit): Promise<MockResponse> => ({
    ok: true,
    json: async () => ({}),
  }),
);

describe("frontend integration", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(async () => {
    document.body.innerHTML = "";
    MockEventSource.instances = [];
    textResponseQueue = [];
    generatedUtteranceId = 0;
    fetchMock.mockClear();
    fetchMock.mockImplementation(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const path = String(input);
      if (path === "/api/v1/config") {
        return {
          ok: true,
          json: async () => ({
            demo_mode: false,
            providers: { sarvam_stt: false, sarvam_tts: false },
            languages: ["en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN"],
          }),
        };
      }
      if (path === "/voice/sessions") {
        return { ok: true, json: async () => ({ session_id: "vs_test" }) };
      }
      if (path === "/voice/sessions/vs_test/text") {
        const response = textResponseQueue.shift();
        if (response) return response;
        generatedUtteranceId += 1;
        return textResponse(`utt_auto_${generatedUtteranceId}`);
      }
      return { ok: true, json: async () => ({}) };
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("EventSource", MockEventSource);
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);

    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    await act(async () => {
      root.render(<App />);
      await Promise.resolve();
    });
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    vi.unstubAllGlobals();
  });

  it("requires an explicit language before typed commands can be submitted", async () => {
    const input = container.querySelector<HTMLInputElement>("#typed-command");
    const sendButton = findButton("Send");
    expect(container.querySelectorAll('[role="radio"]')).toHaveLength(5);
    expect(input?.value).toBe("");
    expect(container.querySelector('[aria-checked="true"]')).toBeNull();

    await act(async () => {
      setInputValue(input, "How much does Ramesh owe?");
    });
    expect(sendButton.disabled).toBe(true);

    await act(async () => {
      findButton("English").click();
    });

    expect(findButton("English").getAttribute("aria-checked")).toBe("true");
    expect(sendButton.disabled).toBe(false);
    expect(container.textContent).toContain("LIVE MODE");
    expect(container.textContent).not.toContain("DEMO MODE");
  });

  it("uses the voice endpoints and renders the balance event for its returned utterance", async () => {
    await selectLanguage("हिन्दी");
    queueTextResponse("utt_balance");
    await submitTypedCommand(container, "How much does Ramesh owe?");

    const createCall = fetchMock.mock.calls.find(([input]) => String(input) === "/voice/sessions");
    const textCall = fetchMock.mock.calls.find(
      ([input]) => String(input) === "/voice/sessions/vs_test/text",
    );
    expect(createCall?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(createCall?.[1]?.body))).toEqual({ language: "hi-IN" });
    expect(textCall?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(textCall?.[1]?.body))).toEqual({
      text: "How much does Ramesh owe?",
      language: "hi-IN",
    });

    const eventSource = getEventSource();
    expect(eventSource.url).toBe("/voice/sessions/vs_test/events");
    await act(async () => {
      emitTranscript(eventSource, "evt_balance_transcript", "utt_balance", "Ramesh balance");
      emitAssistant(eventSource, "evt_balance_text", "utt_balance", "Ramesh owes ₹400.");
      emitCard(eventSource, "evt_balance_card", "cus_1", "Ramesh", "North Street", 40000);
    });

    expect(container.textContent).toContain("Ramesh owes ₹400.");
    expect(container.querySelector(".balance-card")?.textContent).toContain("North Street");
    expect(container.querySelector(".balance-card")?.textContent).toContain("₹400");

    await act(async () => {
      findButton("Developer panel +").click();
    });
    expect(container.querySelector(".event-log")?.textContent).toContain("[assistant_text]");
    expect(container.querySelector(".event-log")?.textContent).toContain("[card]");
  });

  it("clears a balance before hello and ignores historical results after reconnect", async () => {
    await selectLanguage("தமிழ்");
    queueTextResponse("utt_balance");
    await submitTypedCommand(container, "Ramesh balance");
    const eventSource = getEventSource();

    await act(async () => {
      emitTranscript(eventSource, "evt_balance_transcript", "utt_balance", "Ramesh balance");
      emitAssistant(eventSource, "evt_balance_text", "utt_balance", "Ramesh Kumar owes ₹400.");
      emitCard(eventSource, "evt_balance_card", "cus_1", "Ramesh Kumar", "Anna Nagar", 40000);
    });
    expect(container.querySelector(".balance-card")?.textContent).toContain("₹400");

    queueTextResponse("utt_hello");
    await submitTypedCommand(container, "hello");
    expect(
      fetchMock.mock.calls.filter(([input]) => String(input) === "/voice/sessions"),
    ).toHaveLength(1);
    expect(container.querySelector(".balance-card")).toBeNull();
    expect(container.textContent).not.toContain("Ramesh Kumar owes ₹400.");

    await act(async () => {
      eventSource.reconnect();
      emitTranscript(eventSource, "evt_balance_transcript", "utt_balance", "Ramesh balance");
      emitAssistant(eventSource, "evt_balance_text", "utt_balance", "Ramesh Kumar owes ₹400.");
      emitCard(eventSource, "evt_balance_card", "cus_1", "Ramesh Kumar", "Anna Nagar", 40000);
      emitCard(
        eventSource,
        "evt_unseen_old_card",
        "cus_2",
        "Ramesh Babu",
        "T Nagar",
        12500,
      );
      emitTranscript(eventSource, "evt_hello_transcript", "utt_hello", "hello");
      emitAssistant(eventSource, "evt_hello_text", "utt_hello", "Ask customer balance questions.");
    });

    expect(container.textContent).toContain("Ask customer balance questions.");
    expect(container.querySelector(".balance-card")).toBeNull();
    expect(container.textContent).not.toContain("Ramesh Kumar");
    expect(container.textContent).not.toContain("Ramesh Babu");
  });

  it("shows only the latest balance when one balance query follows another", async () => {
    await selectLanguage("English");
    queueTextResponse("utt_kumar");
    await submitTypedCommand(container, "Ramesh Kumar balance");
    const eventSource = getEventSource();

    await act(async () => {
      emitTranscript(eventSource, "evt_kumar_transcript", "utt_kumar", "Ramesh Kumar balance");
      emitAssistant(eventSource, "evt_kumar_text", "utt_kumar", "Ramesh Kumar owes ₹400.");
      emitCard(eventSource, "evt_kumar_card", "cus_1", "Ramesh Kumar", "Anna Nagar", 40000);
    });

    queueTextResponse("utt_babu");
    await submitTypedCommand(container, "Ramesh Babu balance");
    expect(container.querySelector(".balance-card")).toBeNull();
    await act(async () => {
      eventSource.reconnect();
      emitTranscript(
        eventSource,
        "evt_kumar_transcript",
        "utt_kumar",
        "Ramesh Kumar balance",
      );
      emitCard(
        eventSource,
        "evt_unseen_kumar_card",
        "cus_1",
        "Ramesh Kumar",
        "Anna Nagar",
        40000,
      );
      emitTranscript(eventSource, "evt_babu_transcript", "utt_babu", "Ramesh Babu balance");
      emitAssistant(eventSource, "evt_babu_text", "utt_babu", "Ramesh Babu owes ₹125.");
      emitCard(eventSource, "evt_babu_card", "cus_2", "Ramesh Babu", "T Nagar", 12500);
    });

    const card = container.querySelector(".balance-card");
    expect(card?.textContent).toContain("Ramesh Babu");
    expect(card?.textContent).toContain("₹125");
    expect(container.textContent).not.toContain("Ramesh Kumar owes ₹400.");
    expect(card?.textContent).not.toContain("Ramesh Kumar");
  });

  it("does not restore historical clarification options after a new command", async () => {
    await selectLanguage("English");
    queueTextResponse("utt_ambiguous");
    await submitTypedCommand(container, "Ramesh balance");
    const eventSource = getEventSource();

    await act(async () => {
      emitTranscript(eventSource, "evt_ambiguous_transcript", "utt_ambiguous", "Ramesh balance");
      emitClarification(eventSource, "evt_ambiguous_options", [
        { id: "cus_1", label: "Ramesh Kumar, Anna Nagar" },
        { id: "cus_2", label: "Ramesh Babu, T Nagar" },
      ]);
      emitAssistant(
        eventSource,
        "evt_ambiguous_text",
        "utt_ambiguous",
        "Which Ramesh did you mean?",
      );
    });
    expect(container.textContent).toContain("Ramesh Kumar, Anna Nagar");

    queueTextResponse("utt_hello");
    await submitTypedCommand(container, "hello");
    await act(async () => {
      eventSource.reconnect();
      emitTranscript(
        eventSource,
        "evt_ambiguous_transcript",
        "utt_ambiguous",
        "Ramesh balance",
      );
      emitClarification(eventSource, "evt_unseen_old_options", [
        { id: "cus_old", label: "Old replayed customer" },
      ]);
      emitAssistant(
        eventSource,
        "evt_ambiguous_text",
        "utt_ambiguous",
        "Which Ramesh did you mean?",
      );
      emitTranscript(eventSource, "evt_hello_transcript", "utt_hello", "hello");
      emitAssistant(eventSource, "evt_hello_text", "utt_hello", "Ask customer balance questions.");
    });

    expect(container.textContent).toContain("Ask customer balance questions.");
    expect(container.textContent).not.toContain("Ramesh Kumar, Anna Nagar");
    expect(container.textContent).not.toContain("Old replayed customer");
    expect(container.querySelector(".clarification-panel")).toBeNull();
  });

  it("deduplicates already processed events when the SSE stream reconnects", async () => {
    await selectLanguage("English");
    queueTextResponse("utt_once");
    await submitTypedCommand(container, "Ramesh balance");
    const eventSource = getEventSource();

    await act(async () => {
      emitTranscript(eventSource, "evt_once_transcript", "utt_once", "Ramesh balance");
      emitAssistant(eventSource, "evt_once_text", "utt_once", "Ramesh owes ₹400.");
      emitCard(eventSource, "evt_once_card", "cus_1", "Ramesh", "Anna Nagar", 40000);
      findButton("Developer panel +").click();
    });
    await act(async () => {
      eventSource.reconnect();
      emitTranscript(eventSource, "evt_once_transcript", "utt_once", "Ramesh balance");
      emitAssistant(eventSource, "evt_once_text", "utt_once", "Ramesh owes ₹400.");
      emitCard(eventSource, "evt_once_card", "cus_1", "Ramesh", "Anna Nagar", 40000);
    });

    const cardEvents = container.querySelector(".event-log")?.textContent?.match(/\[card\]/g) ?? [];
    expect(cardEvents).toHaveLength(1);
    expect(container.querySelector(".balance-card")?.textContent).toContain("₹400");
  });

  it("buffers current events behind historical replay until the POST identifies the utterance", async () => {
    await selectLanguage("English");
    queueTextResponse("utt_previous");
    await submitTypedCommand(container, "Ramesh balance");
    const eventSource = getEventSource();

    await act(async () => {
      emitTranscript(eventSource, "evt_previous_transcript", "utt_previous", "Ramesh balance");
      emitAssistant(eventSource, "evt_previous_text", "utt_previous", "Old balance response.");
      emitCard(eventSource, "evt_previous_card", "cus_old", "Old Customer", "Old Street", 40000);
    });

    let releaseResponse: (() => void) | undefined;
    textResponseQueue.push(
      new Promise<MockResponse>((resolve) => {
        releaseResponse = () => resolve(textResponse("utt_current"));
      }),
    );
    await submitTypedCommand(container, "hello");
    expect(container.querySelector(".balance-card")).toBeNull();
    expect(container.textContent).not.toContain("Old balance response.");

    await act(async () => {
      eventSource.reconnect();
      emitTranscript(
        eventSource,
        "evt_previous_transcript",
        "utt_previous",
        "Ramesh balance",
      );
      emitCard(
        eventSource,
        "evt_unseen_previous_card",
        "cus_old",
        "Old Customer",
        "Old Street",
        40000,
      );
      emitClarification(eventSource, "evt_unseen_previous_clarification", [
        { id: "cus_old", label: "Old clarification" },
      ]);
      emitTranscript(eventSource, "evt_current_transcript", "utt_current", "hello");
      emitAssistant(eventSource, "evt_current_text", "utt_current", "Current help response.");
    });
    expect(container.querySelector(".balance-card")).toBeNull();
    expect(container.textContent).not.toContain("Current help response.");
    expect(container.textContent).not.toContain("Old clarification");

    const release = releaseResponse;
    if (!release) throw new Error("The deferred text response was not requested.");
    await act(async () => {
      release();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });

    expect(container.textContent).toContain("Current help response.");
    expect(container.querySelector(".balance-card")).toBeNull();
    expect(container.textContent).not.toContain("Old balance response.");
    expect(container.textContent).not.toContain("Old clarification");
  });

  it("keeps customer clarification selection and the resulting balance card working", async () => {
    await selectLanguage("English");
    queueTextResponse("utt_ambiguous");
    await submitTypedCommand(container, "Ramesh balance");
    const eventSource = getEventSource();

    await act(async () => {
      emitTranscript(eventSource, "evt_ambiguous_transcript", "utt_ambiguous", "Ramesh balance");
      emitClarification(eventSource, "evt_ambiguous_options", [
        { id: "cus_1", label: "Ramesh Kumar, Anna Nagar" },
        { id: "cus_2", label: "Ramesh Babu, T Nagar" },
      ]);
      emitAssistant(
        eventSource,
        "evt_ambiguous_text",
        "utt_ambiguous",
        "Which Ramesh did you mean?",
      );
    });
    expect(container.textContent).toContain("Ramesh Kumar, Anna Nagar");

    queueTextResponse("utt_resolved");
    await act(async () => {
      findButton("Ramesh Kumar, Anna Nagar").click();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    const textCalls = fetchMock.mock.calls.filter(
      ([input]) => String(input) === "/voice/sessions/vs_test/text",
    );
    const clarificationCommand = textCalls[textCalls.length - 1];
    expect(JSON.parse(String(clarificationCommand?.[1]?.body))).toEqual({
      text: "How much does Ramesh Kumar owe?",
      language: "en-IN",
    });

    await act(async () => {
      emitTranscript(
        eventSource,
        "evt_resolved_transcript",
        "utt_resolved",
        "How much does Ramesh Kumar owe?",
      );
      emitAssistant(
        eventSource,
        "evt_resolved_text",
        "utt_resolved",
        "Ramesh Kumar owes ₹400.",
      );
      emitCard(
        eventSource,
        "evt_resolved_card",
        "cus_1",
        "Ramesh Kumar",
        "Anna Nagar",
        40000,
      );
    });

    const card = container.querySelector(".balance-card");
    expect(card?.textContent).toContain("Ramesh Kumar");
    expect(card?.textContent).toContain("₹400");
    expect(container.querySelector(".clarification-panel")).toBeNull();
  });
});

function textResponse(utteranceId: string): MockResponse {
  return {
    ok: true,
    json: async () => ({ session_id: "vs_test", utterance_id: utteranceId, intent: "customer_balance" }),
  };
}

function queueTextResponse(utteranceId: string) {
  textResponseQueue.push(Promise.resolve(textResponse(utteranceId)));
}

async function selectLanguage(label: string) {
  await act(async () => {
    findButton(label).click();
  });
}

async function submitTypedCommand(container: HTMLDivElement, text: string) {
  await act(async () => {
    setInputValue(container.querySelector<HTMLInputElement>("#typed-command"), text);
  });

  await act(async () => {
    container
      .querySelector("form")
      ?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await new Promise((resolve) => window.setTimeout(resolve, 0));
  });
}

function getEventSource(): MockEventSource {
  const eventSource = MockEventSource.instances[0];
  if (!eventSource) throw new Error("The voice event stream was not created.");
  return eventSource;
}

function makeEvent(id: string, type: string, data: Record<string, unknown>): TestVoiceEvent {
  return {
    id,
    ts: "2026-01-01T00:00:00Z",
    session_id: "vs_test",
    type,
    data,
  };
}

function emitTranscript(
  eventSource: MockEventSource,
  eventId: string,
  utteranceId: string,
  text: string,
) {
  eventSource.emit(
    makeEvent(eventId, "transcript_final", { text, utterance_id: utteranceId }),
  );
}

function emitAssistant(
  eventSource: MockEventSource,
  eventId: string,
  utteranceId: string,
  text: string,
) {
  eventSource.emit(
    makeEvent(eventId, "assistant_text", {
      text,
      speakable: text,
      utterance_id: utteranceId,
    }),
  );
}

function emitCard(
  eventSource: MockEventSource,
  eventId: string,
  customerId: string,
  name: string,
  locality: string,
  balancePaise: number,
) {
  eventSource.emit(
    makeEvent(eventId, "card", {
      card: "customer_balance",
      payload: {
        customer: { id: customerId, name, locality },
        balance_paise: balancePaise,
        entries: [],
      },
    }),
  );
}

function emitClarification(
  eventSource: MockEventSource,
  eventId: string,
  options: Array<{ id: string; label: string }>,
) {
  eventSource.emit(makeEvent(eventId, "clarification", { slot: "customer", options }));
}

function findButton(label: string): HTMLButtonElement {
  const button = Array.from(document.querySelectorAll("button")).find(
    (candidate) => candidate.textContent?.trim() === label,
  );
  if (!(button instanceof HTMLButtonElement)) {
    throw new Error(`Could not find button "${label}".`);
  }
  return button;
}

function setInputValue(input: HTMLInputElement | null, value: string) {
  if (!input) throw new Error("Could not find typed command input.");
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  if (!setter) throw new Error("Could not update typed command input.");
  setter.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}
