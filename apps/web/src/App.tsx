import { FormEvent, useEffect, useState } from "react";
import { formatPaiseToRupees } from "./lib/format";

interface ConfigResponse {
  demo_mode: boolean;
  providers: Record<string, boolean>;
  languages: string[];
  default_language?: string;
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

const LANGUAGES = [
  { code: "en-IN", label: "English" },
  { code: "hi-IN", label: "हिन्दी" },
  { code: "ta-IN", label: "தமிழ்" },
  { code: "te-IN", label: "తెలుగు" },
  { code: "kn-IN", label: "ಕನ್ನಡ" },
];

export default function App() {
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [language, setLanguage] = useState<string>("ta-IN");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [command, setCommand] = useState<string>("How much does Ramesh owe?");
  const [assistantText, setAssistantText] = useState<string>("");
  const [balanceCard, setBalanceCard] = useState<CustomerBalancePayload | null>(null);
  const [clarifications, setClarifications] = useState<ClarificationOption[]>([]);
  const [showDevPanel, setShowDevPanel] = useState<boolean>(false);
  const [events, setEvents] = useState<VoiceEventEnvelope[]>([]);
  const [statusNote, setStatusNote] = useState<string>("Ready");

  useEffect(() => {
    fetch("/api/v1/config")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: ConfigResponse | null) => {
        if (data) {
          setConfig(data);
          if (data.default_language) setLanguage(data.default_language);
        }
      })
      .catch(() => {
        setConfig({
          demo_mode: true,
          providers: { sarvam_stt: false, sarvam_tts: false, sarvam_doc_ai: false },
          languages: LANGUAGES.map((l) => l.code),
        });
      });
  }, []);

  useEffect(() => {
    if (!sessionId) return;
    const es = new EventSource(`/voice/sessions/${sessionId}/events`);
    const handleEvent = (raw: MessageEvent<string>) => {
      try {
        const evt = JSON.parse(raw.data) as VoiceEventEnvelope;
        setEvents((prev) => [evt, ...prev].slice(0, 20));
        if (evt.type === "assistant_text" && typeof evt.data.text === "string") {
          setAssistantText(evt.data.text);
        } else if (evt.type === "card" && evt.data.card === "customer_balance") {
          setBalanceCard(evt.data.payload as CustomerBalancePayload);
          setClarifications([]);
        } else if (evt.type === "clarification" && Array.isArray(evt.data.options)) {
          setClarifications(evt.data.options as ClarificationOption[]);
        }
      } catch {
        // ignore malformed keepalive payloads
      }
    };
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
    types.forEach((t) => es.addEventListener(t, handleEvent));
    return () => {
      es.close();
    };
  }, [sessionId]);

  async function ensureSession(selectedLanguage: string): Promise<string> {
    if (sessionId) return sessionId;
    const res = await fetch("/voice/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: selectedLanguage }),
    });
    const data = (await res.json()) as { session_id: string };
    setSessionId(data.session_id);
    return data.session_id;
  }

  async function handleLanguageSelect(code: string) {
    setLanguage(code);
    if (sessionId) {
      await fetch(`/voice/sessions/${sessionId}/language`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: code }),
      });
    }
  }

  async function sendTypedCommand(textToSend: string) {
    if (!textToSend.trim()) return;
    setStatusNote("Routing command...");
    const activeId = await ensureSession(language);
    await fetch(`/voice/sessions/${activeId}/text`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: textToSend, language }),
    });
    setStatusNote("Response received");
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    await sendTypedCommand(command);
  }

  const isDemoMode = config ? config.demo_mode : true;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white px-4 py-3">
        <div className="mx-auto flex max-w-md items-center justify-between gap-2">
          <div>
            <h1 className="text-lg font-bold text-slate-900">Retaivo</h1>
            <p className="text-xs text-slate-600">Sri Murugan Stores · Demo Shop</p>
          </div>
          <div className="flex items-center gap-2">
            {isDemoMode && (
              <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-900">
                DEMO MODE
              </span>
            )}
            <button
              type="button"
              onClick={() => setShowDevPanel((v) => !v)}
              className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700"
            >
              Dev
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto flex max-w-md flex-col gap-4 p-4">
        <section aria-label="Language selection" className="rounded-xl bg-white p-3 shadow-sm ring-1 ring-slate-200">
          <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Language (5 equal options)
          </p>
          <div className="grid grid-cols-5 gap-1.5">
            {LANGUAGES.map((lang) => (
              <button
                key={lang.code}
                type="button"
                onClick={() => handleLanguageSelect(lang.code)}
                className={`min-h-11 rounded-lg px-1 py-2 text-xs font-semibold transition ${
                  language === lang.code
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-800 hover:bg-slate-200"
                }`}
              >
                {lang.label}
              </button>
            ))}
          </div>
        </section>

        <section className="rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-sm font-semibold text-slate-900">Typed / Voice Console</span>
            <span className="text-xs text-slate-500">{statusNote}</span>
          </div>

          <form onSubmit={onSubmit} className="flex flex-col gap-2">
            <input
              type="text"
              value={command}
              onChange={(e) => setCommand(e.target.value)}
              placeholder="Ask customer balance or start delivery..."
              className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            />
            <button
              type="submit"
              className="min-h-11 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              Send command
            </button>
          </form>

          {assistantText && (
            <div className="mt-3 rounded-lg bg-slate-100 p-3 text-sm text-slate-900">
              {assistantText}
            </div>
          )}

          {clarifications.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2">
              {clarifications.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => sendTypedCommand(`How much does ${opt.label.split(",")[0]} owe?`)}
                  className="min-h-10 rounded-full border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100"
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}
        </section>

        {balanceCard && (
          <section className="rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
            <div className="flex items-baseline justify-between">
              <div>
                <h2 className="text-base font-bold text-slate-900">{balanceCard.customer.name}</h2>
                <p className="text-xs text-slate-500">{balanceCard.customer.locality}</p>
              </div>
              <p className="text-xl font-bold text-slate-900">
                {formatPaiseToRupees(balanceCard.balance_paise)}
              </p>
            </div>
            {balanceCard.entries && balanceCard.entries.length > 0 && (
              <ul className="mt-3 divide-y divide-slate-100 text-xs">
                {balanceCard.entries.map((entry) => (
                  <li key={entry.id} className="flex items-center justify-between py-1.5">
                    <span className="text-slate-700">
                      {entry.kind} · {entry.ref || entry.ts}
                    </span>
                    <span className="font-semibold text-slate-900">
                      {formatPaiseToRupees(entry.amount_paise)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {showDevPanel && (
          <section className="rounded-xl bg-slate-900 p-3 text-xs text-slate-100">
            <p className="font-semibold">Developer Panel</p>
            <p className="mt-1 text-slate-300">Session: {sessionId ?? "not started"}</p>
            <p className="text-slate-300">
              Providers: {JSON.stringify(config?.providers ?? {})}
            </p>
            <div className="mt-2 max-h-40 overflow-y-auto space-y-1 font-mono text-[11px]">
              {events.map((evt) => (
                <div key={evt.id} className="truncate text-emerald-300">
                  [{evt.type}] {JSON.stringify(evt.data)}
                </div>
              ))}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

