import type { FormEvent } from "react";
import { flushSync as flushReactUpdates } from "react-dom";
import { useEffect, useRef, useState } from "react";
import type { CustomerBalance } from "../types/business";
import {
  type AppConfig,
  type Clarification,
  type CorrelatedVoiceEvent,
  type EventStreamStatus,
  LANGUAGES,
  type LanguageCode,
  type TranscriptEvent,
  type VoiceConnectionState,
  type VoiceEventEnvelope,
  type VoiceHealth,
  type VoiceSession,
} from "../types/voice";
import { isPcm16Connect } from "../lib/pcm16";
import { Pcm16VoiceClient } from "../lib/pcm16VoiceClient";

export interface VoiceAssistantModel {
  config: AppConfig | null;
  language: LanguageCode | null;
  languageOptions: typeof LANGUAGES;
  sessionId: string | null;
  command: string;
  setCommand: (command: string) => void;
  assistantText: string;
  balanceCard: CustomerBalance | null;
  clarification: Clarification | null;
  transcript: TranscriptEvent | null;
  latestTypedCommand: string | null;
  voiceConnectionState: VoiceConnectionState;
  eventStreamStatus: EventStreamStatus;
  liveVoiceAvailable: boolean;
  voiceAvailabilityNote: string;
  isLiveVoiceActive: boolean;
  statusNote: string;
  errorMessage: string;
  isSending: boolean;
  events: VoiceEventEnvelope[];
  currentCommandEvents: VoiceEventEnvelope[];
  showDevPanel: boolean;
  setShowDevPanel: (show: boolean) => void;
  handleLanguageSelect: (code: LanguageCode) => Promise<void>;
  startLiveVoice: () => Promise<void>;
  stopLiveVoice: () => void;
  sendTypedCommand: (text: string) => Promise<void>;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}

export function useVoiceAssistant(): VoiceAssistantModel {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [language, setLanguage] = useState<LanguageCode | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [command, setCommand] = useState("");
  const [assistantText, setAssistantText] = useState("");
  const [balanceCard, setBalanceCard] = useState<CustomerBalance | null>(null);
  const [clarification, setClarification] = useState<Clarification | null>(null);
  const [transcript, setTranscript] = useState<TranscriptEvent | null>(null);
  const [latestTypedCommand, setLatestTypedCommand] = useState<string | null>(null);
  const [voiceConnectionState, setVoiceConnectionState] =
    useState<VoiceConnectionState>("unavailable");
  const [eventStreamStatus, setEventStreamStatus] =
    useState<EventStreamStatus>("not_started");
  const [liveVoiceAvailable, setLiveVoiceAvailable] = useState(false);
  const [voiceAvailabilityNote, setVoiceAvailabilityNote] =
    useState("Checking live voice availability...");
  const [isLiveVoiceActive, setIsLiveVoiceActive] = useState(false);
  const [showDevPanel, setShowDevPanel] = useState(false);
  const [events, setEvents] = useState<VoiceEventEnvelope[]>([]);
  const [currentCommandEvents, setCurrentCommandEvents] = useState<VoiceEventEnvelope[]>([]);
  const [statusNote, setStatusNote] = useState("Loading configuration...");
  const [errorMessage, setErrorMessage] = useState("");
  const [isSending, setIsSending] = useState(false);
  const activeUtteranceIdRef = useRef<string | null>(null);
  const streamUtteranceIdRef = useRef<string | null>(null);
  const pendingCommandEventsRef = useRef<CorrelatedVoiceEvent[]>([]);
  const processedEventIdsRef = useRef(new Set<string>());
  const processedEventOrderRef = useRef<string[]>([]);
  const commandInFlightRef = useRef(false);
  const sessionRef = useRef<VoiceSession | null>(null);
  const liveVoiceClientRef = useRef<Pcm16VoiceClient | null>(null);
  const connectionAttemptIdRef = useRef(0);
  const liveVoiceStartingRef = useRef(false);
  const liveCaptureActiveRef = useRef(false);
  const liveSpeakingRef = useRef(false);
  const liveStartedAtRef = useRef<number | null>(null);
  const mountedRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      connectionAttemptIdRef.current += 1;
      liveVoiceStartingRef.current = false;
      liveCaptureActiveRef.current = false;
      liveSpeakingRef.current = false;
      liveStartedAtRef.current = null;
      liveVoiceClientRef.current?.stop();
      liveVoiceClientRef.current = null;
    };
  }, []);

  useEffect(() => {
    let active = true;

    fetch("/api/v1/config")
      .then((res) => {
        if (!res.ok) throw new Error(`Configuration request failed (${res.status}).`);
        return res.json() as Promise<AppConfig>;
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
        setVoiceConnectionState("error");
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;

    fetch("/voice/health")
      .then((res) => {
        if (!res.ok) throw new Error(`Voice health request failed (${res.status}).`);
        return res.json() as Promise<VoiceHealth>;
      })
      .then((health) => {
        if (!active) return;
        const providers = health.providers ?? {};
        const available =
          health.status === "ok" &&
          !health.demo_mode &&
          health.transport === "websocket" &&
          providers.sarvam_stt === true &&
          providers.sarvam_tts === true;
        setLiveVoiceAvailable(available);
        setVoiceAvailabilityNote(
          available
            ? "Live Sarvam voice is available."
            : health.demo_mode
              ? "Live voice providers are unavailable; typed commands remain ready."
              : "A live WebSocket transport with Sarvam STT and TTS is not available.",
        );
      })
      .catch(() => {
        if (!active) return;
        setLiveVoiceAvailable(false);
        setVoiceAvailabilityNote("Could not verify live voice availability.");
      });

    return () => {
      active = false;
    };
  }, []);

  function applyCommandEvent(evt: VoiceEventEnvelope) {
    setCurrentCommandEvents((previous) => [evt, ...previous].slice(0, 20));
    if (
      (evt.type === "transcript_partial" || evt.type === "transcript_final") &&
      typeof evt.data.text === "string" &&
      typeof evt.data.utterance_id === "string"
    ) {
      setTranscript({
        type: evt.type,
        text: evt.data.text,
        utterance_id: evt.data.utterance_id,
        ...(typeof evt.data.detected_language === "string"
          ? { detected_language: evt.data.detected_language }
          : {}),
      });
    } else if (evt.type === "assistant_text" && typeof evt.data.text === "string") {
      setAssistantText(evt.data.text);
    } else if (evt.type === "card" && evt.data.card === "customer_balance") {
      setBalanceCard(evt.data.payload as CustomerBalance);
      setClarification(null);
    } else if (
      evt.type === "clarification" &&
      Array.isArray(evt.data.options) &&
      (evt.data.slot === "customer" || evt.data.slot === "product" || evt.data.slot === "supplier")
    ) {
      setClarification({
        slot: evt.data.slot,
        options: evt.data.options as Clarification["options"],
      });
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
    setEventStreamStatus("connecting");
    const es = new EventSource(`/voice/sessions/${sessionId}/events`);
    const handleOpen = () => {
      streamUtteranceIdRef.current = null;
      setEventStreamStatus("connected");
    };
    const handleError = (event: Event) => {
      if ("data" in event && typeof event.data === "string") return;
      setEventStreamStatus("disconnected");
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

        const eventTime = Date.parse(evt.ts);
        const liveStartedAt = liveStartedAtRef.current;
        const belongsToLiveCapture =
          liveCaptureActiveRef.current &&
          liveStartedAt !== null &&
          Number.isFinite(eventTime) &&
          eventTime >= liveStartedAt;
        if (liveCaptureActiveRef.current && !belongsToLiveCapture) return;

        if (belongsToLiveCapture && evt.type === "state") {
          if (evt.data.state === "thinking") {
            setVoiceConnectionState("processing");
          } else if (evt.data.state === "speaking") {
            liveSpeakingRef.current = true;
            setVoiceConnectionState("speaking");
          } else if (evt.data.state === "listening" || evt.data.state === "idle") {
            if (!liveSpeakingRef.current) setVoiceConnectionState("listening");
          }
        } else if (
          belongsToLiveCapture &&
          evt.type === "error" &&
          typeof evt.data.message === "string"
        ) {
          setErrorMessage(evt.data.message);
          setVoiceConnectionState("error");
          if (evt.data.recoverable === false) {
            connectionAttemptIdRef.current += 1;
            const liveClient = liveVoiceClientRef.current;
            liveVoiceClientRef.current = null;
            liveVoiceStartingRef.current = false;
            liveCaptureActiveRef.current = false;
            liveSpeakingRef.current = false;
            liveStartedAtRef.current = null;
            liveClient?.stop();
            setIsLiveVoiceActive(false);
            setStatusNote("Live voice stopped. Typed commands remain available.");
          }
        }

        if (
          belongsToLiveCapture &&
          evt.type === "transcript_final" &&
          typeof evt.data.utterance_id === "string"
        ) {
          activeUtteranceIdRef.current = evt.data.utterance_id;
          setAssistantText("");
          setBalanceCard(null);
          setClarification(null);
          setTranscript(null);
          setLatestTypedCommand(null);
          setCurrentCommandEvents([]);
          const pending = pendingCommandEventsRef.current;
          pendingCommandEventsRef.current = [];
          pending.forEach(({ event, utteranceId }) => {
            if (utteranceId === evt.data.utterance_id) applyCommandEvent(event);
          });
        }

        const utteranceId =
          evt.type === "assistant_text" ||
          evt.type === "transcript_partial" ||
          evt.type === "transcript_final"
            ? typeof evt.data.utterance_id === "string"
              ? evt.data.utterance_id
              : null
            : evt.type === "card" || evt.type === "clarification"
              || evt.type === "confirmation_request"
              ? streamUtteranceIdRef.current
              : null;
        if (utteranceId) applyOrQueueCommandEvent(evt, utteranceId);
      } catch {
        // Ignore malformed keepalive payloads.
      }
    };
    es.addEventListener("open", handleOpen);
    es.addEventListener("error", handleError);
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
      es.removeEventListener("error", handleError);
      types.forEach((type) => es.removeEventListener(type, handleEvent));
      es.close();
    };
  }, [sessionId]);

  async function ensureSession(selectedLanguage: LanguageCode): Promise<VoiceSession> {
    const currentSession = sessionRef.current;
    if (sessionId && currentSession?.session_id === sessionId) {
      return currentSession;
    }

    const res = await fetch("/voice/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: selectedLanguage }),
    });
    if (!res.ok) throw new Error(`Voice session request failed (${res.status}).`);

    const data = (await res.json()) as Partial<VoiceSession>;
    if (typeof data.session_id !== "string") {
      throw new Error("Voice session response did not include a session ID.");
    }

    const connect = isPcm16Connect(data.connect) ? data.connect : null;
    const session: VoiceSession = {
      session_id: data.session_id,
      transport: data.transport === "websocket" && connect ? "websocket" : "none",
      connect: data.transport === "websocket" ? connect : null,
      demo_mode: data.demo_mode ?? true,
      providers: data.providers ?? {},
    };
    sessionRef.current = session;
    setSessionId(session.session_id);
    return session;
  }

  async function handleLanguageSelect(code: LanguageCode) {
    if (liveVoiceClientRef.current || liveVoiceStartingRef.current) return;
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
      setVoiceConnectionState("error");
    } finally {
      setIsSending(false);
    }
  }

  function stopLiveVoice() {
    connectionAttemptIdRef.current += 1;
    const client = liveVoiceClientRef.current;
    liveVoiceClientRef.current = null;
    liveVoiceStartingRef.current = false;
    liveCaptureActiveRef.current = false;
    liveSpeakingRef.current = false;
    liveStartedAtRef.current = null;
    setIsLiveVoiceActive(false);
    if (client) client.stop();
    setVoiceConnectionState("disconnected");
    setStatusNote("Voice session stopped. Typed commands remain available.");
  }

  async function startLiveVoice() {
    if (
      !language ||
      !liveVoiceAvailable ||
      liveVoiceStartingRef.current ||
      liveVoiceClientRef.current ||
      isSending
    ) {
      return;
    }

    const attemptId = ++connectionAttemptIdRef.current;
    liveVoiceStartingRef.current = true;
    setErrorMessage("");
    setStatusNote("Connecting to live voice...");
    setVoiceConnectionState("connecting");

    let client: Pcm16VoiceClient | null = null;
    try {
      const session = await ensureSession(language);
      if (!mountedRef.current || connectionAttemptIdRef.current !== attemptId) {
        return;
      }
      if (
        session.demo_mode ||
        session.transport !== "websocket" ||
        !session.providers.sarvam_stt ||
        !session.providers.sarvam_tts ||
        !isPcm16Connect(session.connect)
      ) {
        throw new Error("The voice session did not advertise an available PCM16 live transport.");
      }

      activeUtteranceIdRef.current = null;
      streamUtteranceIdRef.current = null;
      pendingCommandEventsRef.current = [];
      liveSpeakingRef.current = false;
      liveCaptureActiveRef.current = false;
      setLatestTypedCommand(null);

      client = new Pcm16VoiceClient({
        onCaptureStarted: () => {
          if (
            !mountedRef.current ||
            connectionAttemptIdRef.current !== attemptId ||
            liveVoiceClientRef.current !== client
          ) {
            return;
          }
          liveCaptureActiveRef.current = true;
          liveStartedAtRef.current = Date.now();
          setIsLiveVoiceActive(true);
          setVoiceConnectionState("listening");
          setStatusNote("Microphone connected. Speak naturally.");
        },
        onSpeakingChange: (speaking) => {
          if (
            !mountedRef.current ||
            connectionAttemptIdRef.current !== attemptId ||
            liveVoiceClientRef.current !== client
          ) {
            return;
          }
          liveSpeakingRef.current = speaking;
          if (speaking) {
            setVoiceConnectionState("speaking");
          } else if (liveCaptureActiveRef.current) {
            setVoiceConnectionState("listening");
          }
        },
        onError: (message, details) => {
          if (
            !mountedRef.current ||
            connectionAttemptIdRef.current !== attemptId ||
            liveVoiceClientRef.current !== client
          ) {
            return;
          }
          connectionAttemptIdRef.current += 1;
          liveVoiceClientRef.current = null;
          liveVoiceStartingRef.current = false;
          liveCaptureActiveRef.current = false;
          liveSpeakingRef.current = false;
          liveStartedAtRef.current = null;
          client?.stop();
          setIsLiveVoiceActive(false);
          setErrorMessage(message);
          setVoiceConnectionState("error");
          if (details?.code === "PROVIDER_QUOTA_EXCEEDED") {
            setStatusNote("Live voice stopped. Typed commands remain available.");
          } else if (details?.code === "VOICE_HANDSHAKE_FAILED" || details?.recoverable === false) {
            setStatusNote("Live voice stopped. Typed commands remain available.");
          } else {
            setStatusNote("Live voice hit an error. Typed commands remain available.");
          }
        },
        onDisconnected: () => {
          if (
            !mountedRef.current ||
            connectionAttemptIdRef.current !== attemptId ||
            liveVoiceClientRef.current !== client
          ) {
            return;
          }
          connectionAttemptIdRef.current += 1;
          liveVoiceClientRef.current = null;
          liveVoiceStartingRef.current = false;
          liveCaptureActiveRef.current = false;
          liveSpeakingRef.current = false;
          liveStartedAtRef.current = null;
          setIsLiveVoiceActive(false);
          setVoiceConnectionState("disconnected");
          setStatusNote("Voice connection lost. Use typed commands or start live voice again.");
        },
      });
      liveVoiceClientRef.current = client;
      await client.start(session.connect.path);
    } catch (error) {
      client?.stop();
      if (liveVoiceClientRef.current === client) liveVoiceClientRef.current = null;
      if (
        !mountedRef.current ||
        connectionAttemptIdRef.current !== attemptId ||
        (error instanceof Error && error.name === "VoiceConnectionStoppedError")
      ) {
        return;
      }
      liveCaptureActiveRef.current = false;
      liveSpeakingRef.current = false;
      liveStartedAtRef.current = null;
      setIsLiveVoiceActive(false);
      const errorName = error instanceof Error ? error.name : "";
      const message =
        error instanceof Error ? error.message : "Could not start the live voice session.";
      if (errorName === "NotAllowedError" || errorName === "PermissionDeniedError") {
        setVoiceConnectionState("permission_denied");
        setErrorMessage("Microphone permission was denied. Allow microphone access and try again.");
        setStatusNote("Microphone permission is required for live voice. Typed commands still work.");
      } else if (/handshake/i.test(message)) {
        setVoiceConnectionState("error");
        setErrorMessage(message);
        setStatusNote("Live voice WebSocket handshake failed. Typed commands still work.");
      } else {
        setVoiceConnectionState("error");
        setErrorMessage(message);
        setStatusNote("Live voice could not start. Typed commands still work.");
      }
    } finally {
      if (connectionAttemptIdRef.current === attemptId) {
        liveVoiceStartingRef.current = false;
      }
    }
  }

  async function sendTypedCommand(textToSend: string) {
    if (
      !language ||
      !textToSend.trim() ||
      commandInFlightRef.current ||
      liveVoiceClientRef.current ||
      liveVoiceStartingRef.current
    ) {
      return;
    }

    commandInFlightRef.current = true;
    activeUtteranceIdRef.current = null;
    streamUtteranceIdRef.current = null;
    pendingCommandEventsRef.current = [];
    flushReactUpdates(() => {
      setAssistantText("");
      setBalanceCard(null);
      setClarification(null);
      setTranscript(null);
      setCurrentCommandEvents([]);
    });
    setLatestTypedCommand(textToSend);
    setIsSending(true);
    setVoiceConnectionState("processing");
    setStatusNote("Routing command...");
    setErrorMessage("");
    try {
      const activeSession = await ensureSession(language);
      const res = await fetch(`/voice/sessions/${activeSession.session_id}/text`, {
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
      setVoiceConnectionState("unavailable");
    } catch (error) {
      activeUtteranceIdRef.current = null;
      pendingCommandEventsRef.current = [];
      setStatusNote("Command failed");
      setErrorMessage(error instanceof Error ? error.message : "Could not send command.");
      setVoiceConnectionState("error");
    } finally {
      commandInFlightRef.current = false;
      setIsSending(false);
    }
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void sendTypedCommand(command);
  }

  return {
    config,
    language,
    languageOptions: LANGUAGES,
    sessionId,
    command,
    setCommand,
    assistantText,
    balanceCard,
    clarification,
    transcript,
    latestTypedCommand,
    voiceConnectionState,
    eventStreamStatus,
    liveVoiceAvailable,
    voiceAvailabilityNote,
    isLiveVoiceActive,
    statusNote,
    errorMessage,
    isSending,
    events,
    currentCommandEvents,
    showDevPanel,
    setShowDevPanel,
    handleLanguageSelect,
    startLiveVoice,
    stopLiveVoice,
    sendTypedCommand,
    onSubmit,
  };
}
