// @vitest-environment jsdom

import { act } from "react";
import { createRoot, Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { Pcm16VoiceClientCallbacks } from "./lib/pcm16VoiceClient";

const voiceClientStart = vi.fn();
const voiceClientStop = vi.fn();
let voiceClientCallbacks: Pcm16VoiceClientCallbacks | null = null;
let allVoiceClientCallbacks: Pcm16VoiceClientCallbacks[] = [];

vi.mock("./lib/pcm16VoiceClient", () => ({
  Pcm16VoiceClient: class {
    private readonly callbacks: Pcm16VoiceClientCallbacks;

    constructor(callbacks: Pcm16VoiceClientCallbacks) {
      this.callbacks = callbacks;
      voiceClientCallbacks = callbacks;
      allVoiceClientCallbacks.push(callbacks);
    }

    async start(path: string) {
      voiceClientStart(path);
      this.callbacks.onCaptureStarted();
    }

    stop() {
      voiceClientStop();
    }
  },
}));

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
let voiceHealthData: unknown;
let voiceSessionData: unknown;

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
    voiceClientCallbacks = null;
    allVoiceClientCallbacks = [];
    voiceClientStart.mockClear();
    voiceClientStop.mockClear();
    voiceHealthData = {
      status: "ok",
      demo_mode: true,
      transport: "none",
      providers: { sarvam_stt: false, sarvam_tts: false },
    };
    voiceSessionData = { session_id: "vs_test" };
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
      if (path === "/api/v1/suppliers") {
        return {
          ok: true,
          json: async () => ({
            shop_id: "shop_demo",
            suppliers: [
              {
                id: "sup_01",
                name: "Saravana Traders",
                aliases: ["Saravana", "Saravana delivery", "சரவணா டிரேடர்ஸ்"],
              },
              {
                id: "sup_02",
                name: "Kaveri Agencies",
                aliases: ["Kaveri", "Kaveri wholesale"],
              },
            ],
          }),
        };
      }
      if (path === "/api/v1/products") {
        return {
          ok: true,
          json: async () => ({
            shop_id: "shop_demo",
            products: [
              {
                id: "prd_07",
                canonical_name: "Fortune Sunlite Refined Oil 1 L",
                brand: "Fortune",
                pack_size: "1 L",
                unit: "bottle",
                mrp_paise: 11000,
                aliases: ["fortune oil", "ஃபார்ச்சூன் ஆயில்"],
              },
              {
                id: "prd_12",
                canonical_name: "Surf Excel 1 kg",
                brand: "Surf Excel",
                pack_size: "1 kg",
                unit: "pack",
                mrp_paise: 12000,
                aliases: ["surf detergent", "சர்ஃப் எக்செல்"],
              },
            ],
          }),
        };
      }
      if (path === "/voice/health") {
        return { ok: true, json: async () => voiceHealthData };
      }
      if (path === "/voice/sessions") {
        return { ok: true, json: async () => voiceSessionData };
      }
      if (path === "/voice/sessions/vs_test/text" || path === "/voice/sessions/vs_live/text") {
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

  it("shows a voice-first workspace without implying unavailable features are live", () => {
    expect(container.querySelector(".mic-button")?.hasAttribute("disabled")).toBe(true);
    expect(container.textContent).toContain("Voice input is unavailable");
    expect(container.textContent).toContain("Live transcript");
    expect(container.textContent).toContain("Frontend workflow is not integrated yet");
    expect(container.textContent).not.toContain("12 items received");
    expect(findButton("Overview")).toBeTruthy();
    expect(findButton("Receiving")).toBeTruthy();
    expect(findButton("Claims")).toBeTruthy();
    expect(findButton("Voice Assistant").getAttribute("aria-label")).toBe("Voice Assistant");
  });

  it("enables live microphone control only after health and explicit language selection", async () => {
    await act(async () => {
      root.unmount();
    });

    voiceHealthData = {
      status: "ok",
      demo_mode: false,
      transport: "websocket",
      providers: { sarvam_stt: true, sarvam_tts: true },
    };
    voiceSessionData = {
      session_id: "vs_live",
      transport: "websocket",
      demo_mode: false,
      providers: { sarvam_stt: true, sarvam_tts: true },
      connect: {
        path: "/voice/sessions/vs_live/ws",
        protocol: "retaivo.pcm16.v1",
        subprotocol: "retaivo.pcm16.v1",
        input: {
          encoding: "pcm_s16le",
          sample_rate_hz: 16000,
          channels: 1,
          frame_duration_ms: 20,
          frame_samples: 320,
          frame_bytes: 640,
        },
        output: {
          encoding: "pcm_s16le",
          sample_rate_hz: 24000,
          channels: 1,
          framing: "one-websocket-binary-message-per-pipecat-audio-frame",
        },
      },
    };

    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    await act(async () => {
      root.render(<App />);
      await Promise.resolve();
    });

    const microphone = container.querySelector<HTMLButtonElement>(".mic-button");
    expect(microphone?.disabled).toBe(true);
    await selectLanguage("English");
    expect(microphone?.disabled).toBe(false);
    expect(microphone?.getAttribute("aria-label")).toBe("Start live voice");
  });

  it("resets live voice after a fatal provider error and keeps typed commands enabled", async () => {
    await act(async () => {
      root.unmount();
    });

    voiceHealthData = {
      status: "ok",
      demo_mode: false,
      transport: "websocket",
      providers: { sarvam_stt: true, sarvam_tts: true },
    };
    voiceSessionData = {
      session_id: "vs_live",
      transport: "websocket",
      demo_mode: false,
      providers: { sarvam_stt: true, sarvam_tts: true },
      connect: {
        path: "/voice/sessions/vs_live/ws",
        protocol: "retaivo.pcm16.v1",
        subprotocol: "retaivo.pcm16.v1",
        input: {
          encoding: "pcm_s16le",
          sample_rate_hz: 16000,
          channels: 1,
          frame_duration_ms: 20,
          frame_samples: 320,
          frame_bytes: 640,
        },
        output: {
          encoding: "pcm_s16le",
          sample_rate_hz: 24000,
          channels: 1,
          framing: "one-websocket-binary-message-per-pipecat-audio-frame",
        },
      },
    };

    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    await act(async () => {
      root.render(<App />);
      await Promise.resolve();
    });

    await selectLanguage("English");
    const microphone = container.querySelector<HTMLButtonElement>(".mic-button");
    await act(async () => {
      microphone?.click();
      await Promise.resolve();
    });

    expect(microphone?.getAttribute("aria-label")).toBe("Stop live voice");
    expect(container.querySelector<HTMLInputElement>("#typed-command")?.disabled).toBe(true);

    await act(async () => {
      voiceClientCallbacks?.onError(
        "Live voice is unavailable because the speech provider has no remaining credits. Typed commands still work.",
        { code: "PROVIDER_QUOTA_EXCEEDED", recoverable: false },
      );
    });

    expect(voiceClientStop).toHaveBeenCalled();
    expect(microphone?.getAttribute("aria-label")).toBe("Start live voice");
    expect(container.textContent).toContain("Typed commands still work");
    const typedInput = container.querySelector<HTMLInputElement>("#typed-command");
    expect(typedInput?.disabled).toBe(false);

    queueTextResponse("utt_after_quota");
    await submitTypedCommand(container, "How much does Ramesh Kumar owe?");
    const textCall = fetchMock.mock.calls.find(
      ([input]) => String(input) === "/voice/sessions/vs_live/text",
    );
    expect(textCall?.[1]?.method).toBe("POST");
  });

  it("supports repeated start -> stop -> start cycles without page refresh and ignores stale client callbacks", async () => {
    await act(async () => {
      root.unmount();
    });

    voiceHealthData = {
      status: "ok",
      demo_mode: false,
      transport: "websocket",
      providers: { sarvam_stt: true, sarvam_tts: true },
    };
    voiceSessionData = {
      session_id: "vs_live",
      transport: "websocket",
      demo_mode: false,
      providers: { sarvam_stt: true, sarvam_tts: true },
      connect: {
        path: "/voice/sessions/vs_live/ws",
        protocol: "retaivo.pcm16.v1",
        subprotocol: "retaivo.pcm16.v1",
        input: {
          encoding: "pcm_s16le",
          sample_rate_hz: 16000,
          channels: 1,
          frame_duration_ms: 20,
          frame_samples: 320,
          frame_bytes: 640,
        },
        output: {
          encoding: "pcm_s16le",
          sample_rate_hz: 24000,
          channels: 1,
          framing: "one-websocket-binary-message-per-pipecat-audio-frame",
        },
      },
    };

    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    await act(async () => {
      root.render(<App />);
      await Promise.resolve();
    });

    await selectLanguage("English");
    const microphone = container.querySelector<HTMLButtonElement>(".mic-button");

    // Cycle 1: Start -> Stop
    await act(async () => {
      microphone?.click();
      await Promise.resolve();
    });
    expect(microphone?.getAttribute("aria-label")).toBe("Stop live voice");
    expect(voiceClientStart).toHaveBeenCalledTimes(1);

    const firstClientCallbacks = allVoiceClientCallbacks[0];
    await act(async () => {
      microphone?.click();
    });
    expect(voiceClientStop).toHaveBeenCalledTimes(1);
    expect(microphone?.getAttribute("aria-label")).toBe("Start live voice");
    expect(container.textContent).toContain("Disconnected");

    // Cycle 2: Start again without refreshing the page (reuses same HTTP session)
    await act(async () => {
      microphone?.click();
      await Promise.resolve();
    });
    expect(microphone?.getAttribute("aria-label")).toBe("Stop live voice");
    expect(voiceClientStart).toHaveBeenCalledTimes(2);
    expect(
      fetchMock.mock.calls.filter(([input]) => String(input) === "/voice/sessions"),
    ).toHaveLength(1);

    // Late callbacks from the stopped first client must not disrupt the second live connection
    await act(async () => {
      firstClientCallbacks.onDisconnected();
      firstClientCallbacks.onError("Stale connection error", {
        code: "VOICE_PIPELINE_ERROR",
        recoverable: false,
      });
    });
    expect(microphone?.getAttribute("aria-label")).toBe("Stop live voice");
    expect(container.textContent).not.toContain("Stale connection error");

    // Stop cycle 2 and verify typed-command fallback works immediately
    await act(async () => {
      microphone?.click();
    });
    expect(voiceClientStop).toHaveBeenCalledTimes(2);
    expect(microphone?.getAttribute("aria-label")).toBe("Start live voice");

    queueTextResponse("utt_after_stop");
    await submitTypedCommand(container, "What is Ramesh Kumar's outstanding balance?");
    const textCall = fetchMock.mock.calls.find(
      ([input]) => String(input) === "/voice/sessions/vs_live/text",
    );
    expect(textCall?.[1]?.method).toBe("POST");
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

  it("renders real Suppliers and Inventory catalogue views with search and honest disclaimers", async () => {
    await act(async () => {
      findButton("Suppliers").click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(container.textContent).toContain("Saravana Traders");
    expect(container.textContent).toContain("Kaveri Agencies");
    expect(container.textContent).toContain("சரவணா டிரேடர்ஸ்");
    expect(container.textContent).toContain("not stored in the current shop record");

    const supplierSearch = container.querySelector<HTMLInputElement>("#supplier-search");
    await act(async () => {
      setInputValue(supplierSearch, "Kaveri");
    });
    expect(container.textContent).toContain("Kaveri Agencies");
    expect(container.textContent).not.toContain("Saravana Traders");

    await act(async () => {
      findButton("Inventory").click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(container.textContent).toContain("Product catalogue only — stock quantities are not tracked yet");
    expect(container.textContent).toContain("Fortune Sunlite Refined Oil 1 L");
    expect(container.textContent).toContain("₹110");
    expect(container.textContent).toContain("Surf Excel 1 kg");

    const invSearch = container.querySelector<HTMLInputElement>("#inventory-search");
    await act(async () => {
      setInputValue(invSearch, "ஃபார்ச்சூன்");
    });
    expect(container.textContent).toContain("Fortune Sunlite Refined Oil 1 L");
    expect(container.textContent).not.toContain("Surf Excel 1 kg");
  });

  it("runs labelled Receiving and Claims demo workflows locally without mutating backend APIs", async () => {
    const initialCalls = fetchMock.mock.calls.length;

    await act(async () => {
      findButton("Receiving").click();
    });
    expect(container.textContent).toContain("DEMO WORKFLOW — NOT PERSISTED");
    expect(container.textContent).toContain("does not persist a real goods-receiving transaction");

    await act(async () => {
      findButton("Load prepared sample invoice").click();
    });
    expect(container.textContent).toContain("Saravana Traders");
    expect(container.textContent).toContain("INV-DEMO-2026-1128");
    expect(container.textContent).toContain("₹3,600");
    expect(container.textContent).toContain("Potential shortage");

    await act(async () => {
      findButton("Confirm demo preview").click();
    });
    expect(container.textContent).toContain("Demo preview confirmed locally");

    await act(async () => {
      findButton("Claims").click();
    });
    expect(container.textContent).toContain("DEMO PREVIEW — NOT SUBMITTED");
    expect(container.textContent).toContain("Saravana Traders");
    expect(container.textContent).toContain("Surf Excel 1 kg");
    expect(container.textContent).toContain("2 units short");
    expect(container.textContent).toContain("has not been saved to the database");

    // Neither demo workflow sends any backend mutation request
    expect(fetchMock.mock.calls).toHaveLength(initialCalls);
  });

  it("displays real SSE session events in the Activity view without fake counts", async () => {
    await selectLanguage("English");
    queueTextResponse("utt_act");
    await submitTypedCommand(container, "What is Ramesh Kumar's outstanding balance?");
    const eventSource = getEventSource();
    await act(async () => {
      emitTranscript(eventSource, "evt_act_t", "utt_act", "What is Ramesh Kumar's outstanding balance?");
      emitAssistant(eventSource, "evt_act_a", "utt_act", "Ramesh Kumar owes four hundred rupees.");
      emitCard(eventSource, "evt_act_c", "cus_61", "Ramesh Kumar", "Anna Nagar", 40000);
    });

    await act(async () => {
      findButton("Activity").click();
    });

    expect(container.textContent).toContain("Ramesh Kumar owes four hundred rupees.");
    expect(container.textContent).toContain("Customer balance lookup");
    expect(container.textContent).toContain("₹400");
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
