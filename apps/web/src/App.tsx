import { FormEvent, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import "./App.css";
import { formatPaiseToRupees } from "./lib/format";

interface ConfigResponse {
  demo_mode: boolean;
  providers: Record<string, boolean>;
  languages: string[];
  version?: string;
}

interface ClarificationOption {
  id: string;
  label: string;
}

interface CustomerBalancePayload {
  customer: { id: string; name: string; locality: string };
  balance_paise: number;
  breakdown?: { opening_paise: number; credit_sales_paise: number; payments_paise: number };
  entries?: Array<{ id: string; kind: string; amount_paise: number; ts: string; ref: string; source: string }>;
}

interface VoiceEventEnvelope {
  id: string;
  ts: string;
  session_id: string;
  type: string;
  data: Record<string, unknown>;
}

interface CorrelatedVoiceEvent {
  event: VoiceEventEnvelope;
  utteranceId: string;
}

const LANGUAGES = [
  { code: "en-IN", label: "English" },
  { code: "hi-IN", label: "हिन्दी" },
  { code: "ta-IN", label: "தமிழ்" },
  { code: "te-IN", label: "తెలుగు" },
  { code: "kn-IN", label: "ಕನ್ನಡ" },
] as const;

type LanguageCode = (typeof LANGUAGES)[number]["code"];

export default function App() {
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [language, setLanguage] = useState<LanguageCode | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [command, setCommand] = useState("");
  const [assistantText, setAssistantText] = useState("");
  const [balanceCard, setBalanceCard] = useState<CustomerBalancePayload | null>(null);
  const [clarifications, setClarifications] = useState<ClarificationOption[]>([]);
  const [showDevPanel, setShowDevPanel] = useState(false);
  const [events, setEvents] = useState<VoiceEventEnvelope[]>([]);
  const [statusNote, setStatusNote] = useState("Loading configuration...");
  const [errorMessage, setErrorMessage] = useState("");
  const [isSending, setIsSending] = useState(false);
  const activeUtteranceIdRef = useRef<string | null>(null);
  const streamUtteranceIdRef = useRef<string | null>(null);
  const pendingCommandEventsRef = useRef<CorrelatedVoiceEvent[]>([]);
  const processedEventIdsRef = useRef(new Set<string>());
  const processedEventOrderRef = useRef<string[]>([]);
  const commandInFlightRef = useRef(false);

  useEffect(() => {
    let active = true;

    fetch("/api/v1/config")
      .then((res) => {
        if (!res.ok) throw new Error(`Configuration request failed (${res.status}).`);
        return res.json() as Promise<ConfigResponse>;
      })
      .then((data) => {
        if (!active) return;
        setConfig(data);
        setStatusNote("Ready");
      })
      .catch((error: unknown) => {
        if (!active) return;
        setConfig(null);
        setStatusNote("Configuration unavailable");
        setErrorMessage(error instanceof Error ? error.message : "Could not load configuration.");
      });

    return () => {
      active = false;
    };
  }, []);

  function applyCommandEvent(evt: VoiceEventEnvelope) {
    if (evt.type === "assistant_text" && typeof evt.data.text === "string") {
      setAssistantText(evt.data.text);
    } else if (evt.type === "card" && evt.data.card === "customer_balance") {
      setBalanceCard(evt.data.payload as CustomerBalancePayload);
      setClarifications([]);
    } else if (evt.type === "clarification" && Array.isArray(evt.data.options)) {
      setClarifications(evt.data.options as ClarificationOption[]);
    }
  }

  function applyOrQueueCommandEvent(evt: VoiceEventEnvelope, utteranceId: string) {
    if (activeUtteranceIdRef.current === utteranceId) {
      applyCommandEvent(evt);
    } else if (activeUtteranceIdRef.current === null) {
      const pending = pendingCommandEventsRef.current;
      pending.push({ event: evt, utteranceId });
      if (pending.length > 100) pending.shift();
    }
  }

  useEffect(() => {
    if (!sessionId) return;
    const es = new EventSource(`/voice/sessions/${sessionId}/events`);
    const handleOpen = () => {
      streamUtteranceIdRef.current = null;
    };
    const handleEvent = (raw: MessageEvent<string>) => {
      try {
        const evt = JSON.parse(raw.data) as VoiceEventEnvelope;
        if (evt.session_id !== sessionId) return;

        if (evt.type === "transcript_final") {
          streamUtteranceIdRef.current =
            typeof evt.data.utterance_id === "string" ? evt.data.utterance_id : null;
        }

        if (processedEventIdsRef.current.has(evt.id)) return;
        processedEventIdsRef.current.add(evt.id);
        processedEventOrderRef.current.push(evt.id);
        if (processedEventOrderRef.current.length > 500) {
          const oldestId = processedEventOrderRef.current.shift();
          if (oldestId) processedEventIdsRef.current.delete(oldestId);
        }
        setEvents((prev) => [evt, ...prev].slice(0, 20));

        const utteranceId =
          evt.type === "assistant_text"
            ? typeof evt.data.utterance_id === "string"
              ? evt.data.utterance_id
              : null
            : evt.type === "card" || evt.type === "clarification"
              ? streamUtteranceIdRef.current
              : null;
        if (utteranceId) applyOrQueueCommandEvent(evt, utteranceId);
      } catch {
        // Ignore malformed keepalive payloads.
      }
    };
    es.addEventListener("open", handleOpen);
    const types = [
      "state",
      "transcript_partial",
      "transcript_final",
      "assistant_text",
      "card",
      "clarification",
      "confirmation_request",
      "metrics",
      "error",
    ];
    types.forEach((type) => es.addEventListener(type, handleEvent));
    return () => {
      es.removeEventListener("open", handleOpen);
      es.close();
    };
  }, [sessionId]);

  async function ensureSession(selectedLanguage: LanguageCode): Promise<string> {
    if (sessionId) return sessionId;

    const res = await fetch("/voice/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: selectedLanguage }),
    });
    if (!res.ok) throw new Error(`Voice session request failed (${res.status}).`);

    const data = (await res.json()) as { session_id?: unknown };
    if (typeof data.session_id !== "string") {
      throw new Error("Voice session response did not include a session ID.");
    }

    setSessionId(data.session_id);
    return data.session_id;
  }

  async function handleLanguageSelect(code: LanguageCode) {
    setLanguage(code);
    setErrorMessage("");

    if (!sessionId) return;

    setIsSending(true);
    setStatusNote("Switching language...");
    try {
      const res = await fetch(`/voice/sessions/${sessionId}/language`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: code }),
      });
      if (!res.ok) throw new Error(`Language switch failed (${res.status}).`);
      setStatusNote("Ready");
    } catch (error) {
      setStatusNote("Language switch failed");
      setErrorMessage(error instanceof Error ? error.message : "Could not switch language.");
    } finally {
      setIsSending(false);
    }
  }

  async function sendTypedCommand(textToSend: string) {
    if (!language || !textToSend.trim() || commandInFlightRef.current) return;

    commandInFlightRef.current = true;
    activeUtteranceIdRef.current = null;
    streamUtteranceIdRef.current = null;
    pendingCommandEventsRef.current = [];
    flushSync(() => {
      setAssistantText("");
      setBalanceCard(null);
      setClarifications([]);
    });
    setIsSending(true);
    setStatusNote("Routing command...");
    setErrorMessage("");
    try {
      const activeId = await ensureSession(language);
      const res = await fetch(`/voice/sessions/${activeId}/text`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: textToSend, language }),
      });
      if (!res.ok) throw new Error(`Command request failed (${res.status}).`);
      const data = (await res.json()) as { utterance_id?: unknown };
      if (typeof data.utterance_id !== "string" || !data.utterance_id) {
        throw new Error("Command response did not include an utterance ID.");
      }

      activeUtteranceIdRef.current = data.utterance_id;
      const pendingEvents = pendingCommandEventsRef.current;
      pendingCommandEventsRef.current = [];
      pendingEvents.forEach(({ event, utteranceId }) => {
        if (utteranceId === data.utterance_id) applyCommandEvent(event);
      });
      setStatusNote("Response received");
    } catch (error) {
      activeUtteranceIdRef.current = null;
      pendingCommandEventsRef.current = [];
      setStatusNote("Command failed");
      setErrorMessage(error instanceof Error ? error.message : "Could not send command.");
    } finally {
      commandInFlightRef.current = false;
      setIsSending(false);
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    await sendTypedCommand(command);
  }

  const isDemoMode = config?.demo_mode === true;
  const modeLabel = config
    ? isDemoMode
      ? "DEMO MODE"
      : "LIVE MODE"
    : errorMessage
      ? "CONFIG UNAVAILABLE"
      : "CONNECTING";

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="brand">RETAIVO</p>
          <p className="subtitle">Sri Murugan Stores · Demo Shop</p>
        </div>
        <span className={`mode-badge${isDemoMode ? " demo" : ""}`} role="status">
          {modeLabel}
        </span>
      </header>

      <section className="language-panel" aria-labelledby="language-title">
        <h1 id="language-title">Choose your language</h1>
        <div className="language-grid" role="radiogroup" aria-label="Languages">
          {LANGUAGES.map((item) => (
            <button
              key={item.code}
              type="button"
              role="radio"
              aria-checked={language === item.code}
              className={language === item.code ? "language-button selected" : "language-button"}
              onClick={() => handleLanguageSelect(item.code)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </section>

      <section className="voice-console" aria-label="Voice console">
        <button
          className="mic-button"
          type="button"
          aria-label="Microphone unavailable"
          disabled
        >
          MIC
        </button>
        <p className="voice-status">Microphone input is unavailable; use the typed command below.</p>
      </section>

      <section className="typed-fallback" aria-label="Typed command">
        <label htmlFor="typed-command">Type a command</label>
        <form
          className="typed-row"
          onSubmit={(event) => {
            void onSubmit(event);
          }}
        >
          <input
            id="typed-command"
            type="text"
            value={command}
            onChange={(event) => setCommand(event.target.value)}
            placeholder="Example: Ramesh balance"
          />
          <button type="submit" disabled={!language || !command.trim() || isSending}>
            {isSending ? "Sending…" : "Send"}
          </button>
        </form>
        <p className={`status-note${errorMessage ? " error" : ""}`} role={errorMessage ? "alert" : "status"}>
          {errorMessage || statusNote}
        </p>

        {assistantText && (
          <div className="assistant-response" aria-live="polite">
            {assistantText}
          </div>
        )}

        {clarifications.length > 0 && (
          <div className="clarification-panel">
            <p>Which customer did you mean?</p>
            <div className="clarification-options">
              {clarifications.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className="clarification-button"
                  disabled={!language || isSending}
                  onClick={() => {
                    void sendTypedCommand(`How much does ${option.label.split(",")[0]} owe?`);
                  }}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {balanceCard && (
        <section className="balance-card" aria-label="Customer balance">
          <div className="balance-header">
            <div>
              <h2>{balanceCard.customer.name}</h2>
              <p>{balanceCard.customer.locality}</p>
            </div>
            <p className="balance-amount">{formatPaiseToRupees(balanceCard.balance_paise)}</p>
          </div>
          {balanceCard.entries && balanceCard.entries.length > 0 && (
            <ul className="balance-entries">
              {balanceCard.entries.map((entry) => (
                <li key={entry.id}>
                  <span>{entry.kind} · {entry.ref || entry.ts}</span>
                  <span>{formatPaiseToRupees(entry.amount_paise)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section className="developer-section">
        <button
          type="button"
          className="developer-toggle"
          aria-expanded={showDevPanel}
          onClick={() => setShowDevPanel((visible) => !visible)}
        >
          Developer panel {showDevPanel ? "−" : "+"}
        </button>
        {showDevPanel && (
          <div className="developer-panel">
            <p>Session: {sessionId ?? "not started"}</p>
            <p>Providers: {JSON.stringify(config?.providers ?? {})}</p>
            <p>Voice transport: unavailable</p>
            <div className="event-log" aria-label="Voice event log">
              {events.map((event) => (
                <div key={event.id} className="event-log-entry">
                  [{event.type}] {JSON.stringify(event.data)}
                </div>
              ))}
            </div>
          </div>
        )}
      </section>
    </main>
  );
}
