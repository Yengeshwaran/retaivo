import { describe, expect, it } from "vitest";
import {
  decodePcm16Le,
  isPcm16Connect,
  parsePcm16ControlMessage,
  PCM16_PROTOCOL,
} from "./pcm16";

const readyMessage = {
  type: "ready",
  protocol: PCM16_PROTOCOL,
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
};

describe("PCM16 v1 protocol", () => {
  it("accepts only the advertised ready settings", () => {
    expect(parsePcm16ControlMessage(JSON.stringify(readyMessage))).toEqual(readyMessage);
    expect(() =>
      parsePcm16ControlMessage(JSON.stringify({ ...readyMessage, protocol: "pcm16.v0" })),
    ).toThrow("incompatible PCM16 audio settings");
  });

  it("decodes signed little-endian PCM16 samples", () => {
    const bytes = new Uint8Array([0x00, 0x80, 0xff, 0x7f, 0x00, 0x00]);
    expect(decodePcm16Le(bytes.buffer)).toEqual(new Float32Array([-1, 1, 0]));
    expect(() => decodePcm16Le(new Uint8Array([1]).buffer)).toThrow("complete 16-bit samples");
  });

  it("validates the session connect metadata before opening a socket", () => {
    const connect = {
      path: "/voice/sessions/vs_01/ws",
      protocol: PCM16_PROTOCOL,
      subprotocol: PCM16_PROTOCOL,
      input: readyMessage.input,
      output: readyMessage.output,
    };

    expect(isPcm16Connect(connect)).toBe(true);
    expect(isPcm16Connect({ ...connect, input: { ...connect.input, frame_bytes: 320 } })).toBe(false);
  });
});
