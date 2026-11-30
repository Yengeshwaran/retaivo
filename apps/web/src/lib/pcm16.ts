import type { Pcm16Connect } from "../types/voice";

export const PCM16_PROTOCOL = "retaivo.pcm16.v1" as const;
export const PCM16_INPUT_FRAME_BYTES = 640;
export const PCM16_INPUT_SAMPLE_RATE_HZ = 16000;
export const PCM16_OUTPUT_SAMPLE_RATE_HZ = 24000;

export interface Pcm16ReadyMessage {
  type: "ready";
  protocol: typeof PCM16_PROTOCOL;
  input: {
    encoding: "pcm_s16le";
    sample_rate_hz: 16000;
    channels: 1;
    frame_duration_ms: 20;
    frame_samples: 320;
    frame_bytes: 640;
  };
  output: {
    encoding: "pcm_s16le";
    sample_rate_hz: 24000;
    channels: 1;
    framing: "one-websocket-binary-message-per-pipecat-audio-frame";
  };
}

export type Pcm16ControlMessage =
  | Pcm16ReadyMessage
  | { type: "tts_start" | "tts_end" | "interruption" }
  | { type: "error"; code: string; message: string; recoverable: boolean };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export function isPcm16Connect(value: unknown): value is Pcm16Connect {
  if (!isRecord(value) || !isRecord(value.input) || !isRecord(value.output)) return false;
  return (
    value.protocol === PCM16_PROTOCOL &&
    value.subprotocol === PCM16_PROTOCOL &&
    typeof value.path === "string" &&
    value.path.startsWith("/voice/sessions/") &&
    value.path.endsWith("/ws") &&
    value.input.encoding === "pcm_s16le" &&
    value.input.sample_rate_hz === PCM16_INPUT_SAMPLE_RATE_HZ &&
    value.input.channels === 1 &&
    value.input.frame_duration_ms === 20 &&
    value.input.frame_samples === 320 &&
    value.input.frame_bytes === PCM16_INPUT_FRAME_BYTES &&
    value.output.encoding === "pcm_s16le" &&
    value.output.sample_rate_hz === PCM16_OUTPUT_SAMPLE_RATE_HZ &&
    value.output.channels === 1 &&
    value.output.framing === "one-websocket-binary-message-per-pipecat-audio-frame"
  );
}

export function parsePcm16ControlMessage(raw: string): Pcm16ControlMessage {
  const parsed: unknown = JSON.parse(raw);
  if (!isRecord(parsed) || typeof parsed.type !== "string") {
    throw new Error("Invalid PCM16 WebSocket control message.");
  }

  if (parsed.type === "ready") {
    if (
      parsed.protocol !== PCM16_PROTOCOL ||
      !isRecord(parsed.input) ||
      !isRecord(parsed.output) ||
      parsed.input.encoding !== "pcm_s16le" ||
      parsed.input.sample_rate_hz !== PCM16_INPUT_SAMPLE_RATE_HZ ||
      parsed.input.channels !== 1 ||
      parsed.input.frame_duration_ms !== 20 ||
      parsed.input.frame_samples !== 320 ||
      parsed.input.frame_bytes !== PCM16_INPUT_FRAME_BYTES ||
      parsed.output.encoding !== "pcm_s16le" ||
      parsed.output.sample_rate_hz !== PCM16_OUTPUT_SAMPLE_RATE_HZ ||
      parsed.output.channels !== 1 ||
      parsed.output.framing !== "one-websocket-binary-message-per-pipecat-audio-frame"
    ) {
      throw new Error("Voice service returned incompatible PCM16 audio settings.");
    }

    return {
      type: "ready",
      protocol: PCM16_PROTOCOL,
      input: {
        encoding: "pcm_s16le",
        sample_rate_hz: PCM16_INPUT_SAMPLE_RATE_HZ,
        channels: 1,
        frame_duration_ms: 20,
        frame_samples: 320,
        frame_bytes: PCM16_INPUT_FRAME_BYTES,
      },
      output: {
        encoding: "pcm_s16le",
        sample_rate_hz: PCM16_OUTPUT_SAMPLE_RATE_HZ,
        channels: 1,
        framing: "one-websocket-binary-message-per-pipecat-audio-frame",
      },
    };
  }

  if (parsed.type === "tts_start" || parsed.type === "tts_end" || parsed.type === "interruption") {
    return { type: parsed.type };
  }

  if (
    parsed.type === "error" &&
    typeof parsed.code === "string" &&
    typeof parsed.message === "string" &&
    typeof parsed.recoverable === "boolean"
  ) {
    return {
      type: "error",
      code: parsed.code,
      message: parsed.message,
      recoverable: parsed.recoverable,
    };
  }

  throw new Error("Voice service sent an unsupported PCM16 control message.");
}

export function decodePcm16Le(audio: ArrayBuffer): Float32Array {
  if (audio.byteLength === 0 || audio.byteLength % 2 !== 0) {
    throw new Error("PCM16 audio payload must contain complete 16-bit samples.");
  }

  const view = new DataView(audio);
  const samples = new Float32Array(audio.byteLength / 2);
  for (let index = 0; index < samples.length; index += 1) {
    const sample = view.getInt16(index * 2, true);
    samples[index] = sample < 0 ? sample / 32768 : sample / 32767;
  }
  return samples;
}
