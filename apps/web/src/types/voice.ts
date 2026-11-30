export const LANGUAGES = [
  { code: "en-IN", label: "English" },
  { code: "hi-IN", label: "हिन्दी" },
  { code: "ta-IN", label: "தமிழ்" },
  { code: "te-IN", label: "తెలుగు" },
  { code: "kn-IN", label: "ಕನ್ನಡ" },
] as const;

export type LanguageCode = (typeof LANGUAGES)[number]["code"];

export interface AppConfig {
  demo_mode: boolean;
  providers: Record<string, boolean>;
  languages: string[];
  version?: string;
}

export type VoiceConnectionState =
  | "unavailable"
  | "connecting"
  | "connected"
  | "listening"
  | "processing"
  | "speaking"
  | "disconnected"
  | "permission_denied"
  | "error";

export type EventStreamStatus =
  | "not_started"
  | "connecting"
  | "connected"
  | "disconnected";

export type VoiceEventType =
  | "state"
  | "transcript_partial"
  | "transcript_final"
  | "assistant_text"
  | "card"
  | "confirmation_request"
  | "clarification"
  | "error"
  | "metrics";

export interface VoiceEventEnvelope {
  id: string;
  ts: string;
  session_id: string;
  type: VoiceEventType;
  data: Record<string, unknown>;
}

export interface TranscriptEvent {
  type: "transcript_partial" | "transcript_final";
  text: string;
  utterance_id: string;
  detected_language?: string;
}

export interface AssistantResponse {
  text: string;
  speakable: string;
  utterance_id?: string;
}

export interface VoiceSession {
  session_id: string;
  transport: "none" | "websocket";
  connect: Pcm16Connect | null;
  demo_mode: boolean;
  providers: Record<string, boolean>;
}

export interface Pcm16AudioFormat {
  encoding: "pcm_s16le";
  sample_rate_hz: number;
  channels: 1;
  frame_duration_ms?: 20;
  frame_samples?: 320;
  frame_bytes?: 640;
  framing?: "one-websocket-binary-message-per-pipecat-audio-frame";
}

export interface Pcm16Connect {
  path: string;
  protocol: "retaivo.pcm16.v1";
  subprotocol: "retaivo.pcm16.v1";
  input: Pcm16AudioFormat;
  output: Pcm16AudioFormat;
}

export interface VoiceHealth {
  status: string;
  demo_mode: boolean;
  transport: "none" | "websocket";
  providers: Record<string, boolean>;
}

export interface ClarificationOption {
  id: string;
  label: string;
}

export interface Clarification {
  slot: "customer" | "product" | "supplier";
  options: ClarificationOption[];
}

export interface CorrelatedVoiceEvent {
  event: VoiceEventEnvelope;
  utteranceId: string;
}
