// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from "vitest";
import { PCM16_PROTOCOL } from "./pcm16";
import { Pcm16VoiceClient } from "./pcm16VoiceClient";

class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];

  readyState = MockWebSocket.CONNECTING;
  protocol = "";
  binaryType = "blob";
  sent: Array<string | ArrayBuffer> = [];
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  private listeners = new Map<string, Set<(event: Event) => void>>();

  constructor(
    readonly url: string,
    readonly protocols: string | string[],
  ) {
    MockWebSocket.instances.push(this);
    queueMicrotask(() => {
      this.protocol = PCM16_PROTOCOL;
      this.readyState = MockWebSocket.OPEN;
      this.dispatch("open", new Event("open"));
      this.sendControl({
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
      });
    });
  }

  addEventListener(type: string, listener: (event: Event) => void) {
    const listeners = this.listeners.get(type) ?? new Set();
    listeners.add(listener);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type: string, listener: (event: Event) => void) {
    this.listeners.get(type)?.delete(listener);
  }

  send(data: string | ArrayBuffer) {
    this.sent.push(data);
  }

  close() {
    if (this.readyState === MockWebSocket.CLOSED) return;
    this.readyState = MockWebSocket.CLOSED;
    this.dispatch("close", new CloseEvent("close"));
  }

  sendControl(message: unknown) {
    this.onmessage?.(
      new MessageEvent("message", {
        data: JSON.stringify(message),
      }),
    );
  }

  sendAudio(audio: ArrayBuffer) {
    this.onmessage?.(new MessageEvent("message", { data: audio }));
  }

  private dispatch(type: string, event: Event) {
    if (type === "error") this.onerror?.(event);
    if (type === "close") this.onclose?.(event as CloseEvent);
    this.listeners.get(type)?.forEach((listener) => listener(event));
  }
}

class MockAudioContext {
  static instances: MockAudioContext[] = [];
  state = "running";
  currentTime = 1;
  destination = {};
  close = vi.fn(async () => {
    this.state = "closed";
  });
  resume = vi.fn(async () => {});
  audioWorklet = { addModule: vi.fn(async () => {}) };
  buffers: Array<{ sampleRate: number; samples: Float32Array }> = [];
  sources: MockAudioSource[] = [];

  constructor() {
    MockAudioContext.instances.push(this);
  }

  createMediaStreamSource() {
    return { connect: vi.fn(), disconnect: vi.fn() };
  }

  createBuffer(_channels: number, length: number, sampleRate: number) {
    const samples = new Float32Array(length);
    this.buffers.push({ sampleRate, samples });
    return {
      duration: length / sampleRate,
      copyToChannel: (data: Float32Array) => samples.set(data),
    };
  }

  createBufferSource() {
    const source = new MockAudioSource();
    this.sources.push(source);
    return source;
  }
}

class MockAudioSource {
  buffer: unknown = null;
  onended: (() => void) | null = null;
  connect = vi.fn();
  disconnect = vi.fn();
  start = vi.fn();
  stop = vi.fn();
}

class MockAudioWorkletNode {
  static instances: MockAudioWorkletNode[] = [];
  port = { onmessage: null as ((event: MessageEvent) => void) | null, close: vi.fn() };
  connect = vi.fn();
  disconnect = vi.fn();

  constructor() {
    MockAudioWorkletNode.instances.push(this);
  }
}

afterEach(() => {
  vi.unstubAllGlobals();
  MockWebSocket.instances = [];
  MockAudioContext.instances = [];
  MockAudioWorkletNode.instances = [];
});

describe("Pcm16VoiceClient", () => {
  it("waits for the negotiated protocol, streams captured PCM, and plays 24 kHz output", async () => {
    const track = { stop: vi.fn() };
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn(async () => ({ getTracks: () => [track] })) },
    });
    vi.stubGlobal("WebSocket", MockWebSocket);
    vi.stubGlobal("AudioContext", MockAudioContext);
    vi.stubGlobal("AudioWorkletNode", MockAudioWorkletNode);

    const onCaptureStarted = vi.fn();
    const onSpeakingChange = vi.fn();
    const onError = vi.fn();
    const onDisconnected = vi.fn();
    const client = new Pcm16VoiceClient({
      onCaptureStarted,
      onSpeakingChange,
      onError,
      onDisconnected,
    });

    await client.start("/voice/sessions/vs_01/ws");
    const socket = MockWebSocket.instances[0];
    expect(socket.protocols).toBe(PCM16_PROTOCOL);
    expect(onCaptureStarted).toHaveBeenCalledOnce();

    const inputFrame = new ArrayBuffer(640);
    MockAudioWorkletNode.instances[0].port.onmessage?.(
      new MessageEvent("message", { data: { type: "audio", pcm16: inputFrame } }),
    );
    expect(socket.sent).toEqual([inputFrame]);

    socket.sendControl({ type: "tts_start" });
    socket.sendAudio(new Uint8Array([0x00, 0x00, 0xff, 0x7f]).buffer);
    socket.sendControl({ type: "tts_end" });
    expect(onSpeakingChange).toHaveBeenCalledWith(true);
    expect(onSpeakingChange).not.toHaveBeenCalledWith(false);
    expect(MockAudioContext.instances[0].buffers[0].sampleRate).toBe(24000);

    MockAudioContext.instances[0].sources[0].onended?.();
    expect(onSpeakingChange).toHaveBeenLastCalledWith(false);

    client.stop();
    expect(track.stop).toHaveBeenCalledOnce();
    expect(MockAudioContext.instances[0].close).toHaveBeenCalledOnce();
    expect(socket.readyState).toBe(MockWebSocket.CLOSED);
    expect(onDisconnected).not.toHaveBeenCalled();
    expect(onError).not.toHaveBeenCalled();
  });

  it("stops capture on a fatal provider error and does not auto-reconnect", async () => {
    const track = { stop: vi.fn() };
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn(async () => ({ getTracks: () => [track] })) },
    });
    vi.stubGlobal("WebSocket", MockWebSocket);
    vi.stubGlobal("AudioContext", MockAudioContext);
    vi.stubGlobal("AudioWorkletNode", MockAudioWorkletNode);

    const onError = vi.fn();
    const onDisconnected = vi.fn();
    const client = new Pcm16VoiceClient({
      onCaptureStarted: vi.fn(),
      onSpeakingChange: vi.fn(),
      onError,
      onDisconnected,
    });

    await client.start("/voice/sessions/vs_01/ws");
    MockWebSocket.instances[0].sendControl({
      type: "error",
      code: "PROVIDER_QUOTA_EXCEEDED",
      message: "Live voice is unavailable because the speech provider has no remaining credits. Typed commands still work.",
      recoverable: false,
    });

    expect(onError).toHaveBeenCalledWith(
      expect.stringContaining("Typed commands still work"),
      { code: "PROVIDER_QUOTA_EXCEEDED", recoverable: false },
    );
    expect(track.stop).toHaveBeenCalledOnce();
    expect(MockWebSocket.instances[0].readyState).toBe(MockWebSocket.CLOSED);
    expect(onDisconnected).not.toHaveBeenCalled();
    expect(MockWebSocket.instances).toHaveLength(1);
  });

  it("closes the socket and reports microphone permission denial", async () => {
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn(async () => {
          throw new DOMException("Permission denied", "NotAllowedError");
        }),
      },
    });
    vi.stubGlobal("WebSocket", MockWebSocket);
    vi.stubGlobal("AudioContext", MockAudioContext);
    vi.stubGlobal("AudioWorkletNode", MockAudioWorkletNode);

    const client = new Pcm16VoiceClient({
      onCaptureStarted: vi.fn(),
      onSpeakingChange: vi.fn(),
      onError: vi.fn(),
      onDisconnected: vi.fn(),
    });

    await expect(client.start("/voice/sessions/vs_01/ws")).rejects.toMatchObject({
      name: "NotAllowedError",
    });
    expect(MockWebSocket.instances[0].readyState).toBe(MockWebSocket.CLOSED);
    expect(MockAudioContext.instances).toHaveLength(0);
  });

  it("supports repeated start -> stop -> start cycles and releases all audio resources each time", async () => {
    const tracks: Array<{ stop: ReturnType<typeof vi.fn> }> = [];
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn(async () => {
          const track = { stop: vi.fn() };
          tracks.push(track);
          return { getTracks: () => [track] };
        }),
      },
    });
    vi.stubGlobal("WebSocket", MockWebSocket);
    vi.stubGlobal("AudioContext", MockAudioContext);
    vi.stubGlobal("AudioWorkletNode", MockAudioWorkletNode);

    const onCaptureStarted = vi.fn();
    const onError = vi.fn();
    const onDisconnected = vi.fn();
    const client = new Pcm16VoiceClient({
      onCaptureStarted,
      onSpeakingChange: vi.fn(),
      onError,
      onDisconnected,
    });

    for (let cycle = 0; cycle < 3; cycle += 1) {
      await client.start("/voice/sessions/vs_01/ws");
      const socket = MockWebSocket.instances[cycle];
      const context = MockAudioContext.instances[cycle];
      const worklet = MockAudioWorkletNode.instances[cycle];

      // Start playback during capture to verify playback nodes are also stopped & disconnected
      socket.sendControl({ type: "tts_start" });
      socket.sendAudio(new Uint8Array([0x00, 0x00, 0xff, 0x7f]).buffer);
      const playbackSource = context.sources[0];

      client.stop();

      expect(tracks[cycle].stop).toHaveBeenCalledOnce();
      expect(worklet.port.close).toHaveBeenCalledOnce();
      expect(worklet.port.onmessage).toBeNull();
      expect(worklet.disconnect).toHaveBeenCalledOnce();
      expect(playbackSource.stop).toHaveBeenCalledOnce();
      expect(playbackSource.disconnect).toHaveBeenCalledOnce();
      expect(context.close).toHaveBeenCalledOnce();
      expect(socket.readyState).toBe(MockWebSocket.CLOSED);
    }

    expect(onCaptureStarted).toHaveBeenCalledTimes(3);
    expect(onError).not.toHaveBeenCalled();
    expect(onDisconnected).not.toHaveBeenCalled();
  });

  it("cancels cleanly when stop() is called while WebSocket is still connecting", async () => {
    class PendingWebSocket extends MockWebSocket {
      constructor(url: string, protocols: string | string[]) {
        super(url, protocols);
        // Prevent automatic open microtask from firing by resetting readyState before microtask runs
        this.readyState = MockWebSocket.CONNECTING;
      }
    }
    // Use a dedicated socket that never auto-opens
    class NeverOpenWebSocket {
      static CONNECTING = 0;
      static OPEN = 1;
      static CLOSING = 2;
      static CLOSED = 3;
      static instances: NeverOpenWebSocket[] = [];
      readyState = NeverOpenWebSocket.CONNECTING;
      protocol = "";
      binaryType = "blob";
      onmessage: ((event: MessageEvent) => void) | null = null;
      onerror: ((event: Event) => void) | null = null;
      onclose: ((event: CloseEvent) => void) | null = null;
      addEventListener = vi.fn();
      removeEventListener = vi.fn();
      close = vi.fn(() => {
        this.readyState = NeverOpenWebSocket.CLOSED;
      });
      constructor() {
        NeverOpenWebSocket.instances.push(this);
      }
    }

    const getUserMedia = vi.fn();
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia },
    });
    vi.stubGlobal("WebSocket", NeverOpenWebSocket);
    vi.stubGlobal("AudioContext", MockAudioContext);
    vi.stubGlobal("AudioWorkletNode", MockAudioWorkletNode);

    const onCaptureStarted = vi.fn();
    const onError = vi.fn();
    const onDisconnected = vi.fn();
    const client = new Pcm16VoiceClient({
      onCaptureStarted,
      onSpeakingChange: vi.fn(),
      onError,
      onDisconnected,
    });

    const startPromise = client.start("/voice/sessions/vs_01/ws");
    client.stop();

    await expect(startPromise).rejects.toMatchObject({ name: "VoiceConnectionStoppedError" });
    expect(NeverOpenWebSocket.instances[0].close).toHaveBeenCalledOnce();
    expect(getUserMedia).not.toHaveBeenCalled();
    expect(MockAudioContext.instances).toHaveLength(0);
    expect(onCaptureStarted).not.toHaveBeenCalled();
    expect(onError).not.toHaveBeenCalled();
    expect(onDisconnected).not.toHaveBeenCalled();
    void PendingWebSocket;
  });

  it("stops late-resolved microphone tracks when stop() is called during getUserMedia", async () => {
    const track = { stop: vi.fn() };
    let resolveMic!: (stream: { getTracks: () => Array<{ stop: ReturnType<typeof vi.fn> }> }) => void;
    const micPromise = new Promise<{ getTracks: () => Array<{ stop: ReturnType<typeof vi.fn> }> }>(
      (resolve) => {
        resolveMic = resolve;
      },
    );
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn(() => micPromise) },
    });
    vi.stubGlobal("WebSocket", MockWebSocket);
    vi.stubGlobal("AudioContext", MockAudioContext);
    vi.stubGlobal("AudioWorkletNode", MockAudioWorkletNode);

    const onCaptureStarted = vi.fn();
    const client = new Pcm16VoiceClient({
      onCaptureStarted,
      onSpeakingChange: vi.fn(),
      onError: vi.fn(),
      onDisconnected: vi.fn(),
    });

    const startPromise = client.start("/voice/sessions/vs_01/ws");
    // Wait until WebSocket open + ready have completed and start() is awaiting getUserMedia
    await new Promise((resolve) => window.setTimeout(resolve, 0));

    client.stop();
    resolveMic({ getTracks: () => [track] });

    await expect(startPromise).rejects.toMatchObject({ name: "VoiceConnectionStoppedError" });
    expect(track.stop).toHaveBeenCalledOnce();
    expect(MockAudioContext.instances).toHaveLength(0);
    expect(onCaptureStarted).not.toHaveBeenCalled();
  });
});
