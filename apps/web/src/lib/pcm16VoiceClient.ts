import {
  decodePcm16Le,
  parsePcm16ControlMessage,
  PCM16_PROTOCOL,
  type Pcm16ReadyMessage,
} from "./pcm16";

export interface Pcm16VoiceErrorDetails {
  code?: string;
  recoverable?: boolean;
}

export interface Pcm16VoiceClientCallbacks {
  onCaptureStarted: () => void;
  onSpeakingChange: (speaking: boolean) => void;
  onError: (message: string, details?: Pcm16VoiceErrorDetails) => void;
  onDisconnected: () => void;
}

export class VoiceConnectionStoppedError extends Error {
  constructor(message = "Live voice connection was stopped.") {
    super(message);
    this.name = "VoiceConnectionStoppedError";
  }
}

export class Pcm16VoiceClient {
  private socket: WebSocket | null = null;
  private stream: MediaStream | null = null;
  private audioContext: AudioContext | null = null;
  private mediaSource: MediaStreamAudioSourceNode | null = null;
  private captureNode: AudioWorkletNode | null = null;
  private readonly playbackSources = new Set<AudioBufferSourceNode>();
  private nextPlaybackTime = 0;
  private ttsEnded = false;
  private intentionalStop = false;
  private captureStarted = false;
  private openReject: ((error: Error) => void) | null = null;
  private readyResolve: ((ready: Pcm16ReadyMessage) => void) | null = null;
  private readyReject: ((error: Error) => void) | null = null;

  constructor(private readonly callbacks: Pcm16VoiceClientCallbacks) {}

  async start(path: string): Promise<void> {
    if (this.socket) throw new Error("A live voice connection is already active.");
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("This browser does not provide microphone capture.");
    }
    if (!window.AudioContext || !window.AudioWorkletNode) {
      throw new Error("This browser does not support live PCM audio.");
    }

    this.intentionalStop = false;
    const socketUrl = new URL(path, window.location.href);
    socketUrl.protocol = socketUrl.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(socketUrl.toString(), PCM16_PROTOCOL);
    this.socket = socket;
    socket.binaryType = "arraybuffer";

    const readyPromise = new Promise<Pcm16ReadyMessage>((resolve, reject) => {
      this.readyResolve = resolve;
      this.readyReject = reject;
    });
    // Prevent unhandled rejection if stop() rejects readyPromise while waitForSocketOpen is still pending.
    readyPromise.catch(() => {});

    socket.onmessage = (event) => this.handleMessage(socket, event);
    socket.onerror = () => {
      if (this.intentionalStop || this.socket !== socket) return;
      const error = new Error("The live voice WebSocket handshake failed.");
      this.readyReject?.(error);
      if (this.captureStarted) {
        this.callbacks.onError(error.message, { code: "VOICE_HANDSHAKE_FAILED", recoverable: false });
      }
    };
    socket.onclose = () => this.handleClose(socket);

    try {
      await this.waitForSocketOpen(socket);
      this.assertActive(socket);
      if (socket.protocol !== PCM16_PROTOCOL) {
        throw new Error("Voice service did not negotiate the PCM16 v1 protocol.");
      }
      await this.waitForReady(readyPromise);
      this.assertActive(socket);

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: { ideal: 1 },
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });
      if (this.intentionalStop || this.socket !== socket) {
        stream.getTracks().forEach((track) => track.stop());
        throw new VoiceConnectionStoppedError();
      }
      this.stream = stream;

      const audioContext = new AudioContext();
      this.audioContext = audioContext;
      await audioContext.audioWorklet.addModule("/pcm16-capture-worklet.js");
      this.assertActive(socket);
      await audioContext.resume();
      this.assertActive(socket);

      this.mediaSource = audioContext.createMediaStreamSource(stream);
      this.captureNode = new AudioWorkletNode(audioContext, "retaivo-pcm16-capture", {
        numberOfInputs: 1,
        numberOfOutputs: 1,
        outputChannelCount: [1],
        channelCount: 1,
      });
      this.captureNode.port.onmessage = (event: MessageEvent<{ type?: unknown; pcm16?: unknown }>) => {
        if (
          !this.intentionalStop &&
          this.socket === socket &&
          event.data?.type === "audio" &&
          event.data.pcm16 instanceof ArrayBuffer &&
          socket.readyState === WebSocket.OPEN
        ) {
          socket.send(event.data.pcm16);
        }
      };
      this.mediaSource.connect(this.captureNode);
      this.captureNode.connect(audioContext.destination);

      this.captureStarted = true;
      this.callbacks.onCaptureStarted();
    } catch (error) {
      this.openReject = null;
      this.readyReject = null;
      this.stop();
      throw error;
    } finally {
      this.openReject = null;
      this.readyResolve = null;
      this.readyReject = null;
    }
  }

  stop(): void {
    this.intentionalStop = true;
    this.captureStarted = false;
    const stopError = new VoiceConnectionStoppedError();
    const openReject = this.openReject;
    const readyReject = this.readyReject;
    this.openReject = null;
    this.readyResolve = null;
    this.readyReject = null;
    openReject?.(stopError);
    readyReject?.(stopError);

    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
        socket.close(1000, "client stopped");
      }
    }

    this.clearPlayback();
    this.releaseCapture(true);
  }

  private assertActive(socket: WebSocket): void {
    if (this.intentionalStop || this.socket !== socket) {
      throw new VoiceConnectionStoppedError();
    }
  }

  private async waitForSocketOpen(socket: WebSocket): Promise<void> {
    await new Promise<void>((resolve, reject) => {
      const timeout = window.setTimeout(() => {
        cleanup();
        reject(new Error("Timed out connecting to the live voice service."));
      }, 10000);
      const cleanup = () => {
        window.clearTimeout(timeout);
        if (this.openReject === handleStop) this.openReject = null;
        socket.removeEventListener("open", handleOpen);
        socket.removeEventListener("error", handleError);
        socket.removeEventListener("close", handleClose);
      };
      const handleStop = (error: Error) => {
        cleanup();
        reject(error);
      };
      const handleOpen = () => {
        cleanup();
        resolve();
      };
      const handleError = () => {
        cleanup();
        reject(new Error("The live voice WebSocket handshake failed."));
      };
      const handleClose = () => {
        cleanup();
        reject(
          this.intentionalStop
            ? new VoiceConnectionStoppedError()
            : new Error("The live voice WebSocket handshake was rejected."),
        );
      };
      this.openReject = handleStop;
      socket.addEventListener("open", handleOpen, { once: true });
      socket.addEventListener("error", handleError, { once: true });
      socket.addEventListener("close", handleClose, { once: true });
    });
  }

  private async waitForReady(ready: Promise<Pcm16ReadyMessage>): Promise<void> {
    let timeoutId = 0;
    try {
      await Promise.race([
        ready,
        new Promise<never>((_, reject) => {
          timeoutId = window.setTimeout(
            () => reject(new Error("Voice service did not confirm the PCM16 protocol.")),
            10000,
          );
        }),
      ]);
    } finally {
      window.clearTimeout(timeoutId);
    }
  }

  private handleMessage(socket: WebSocket, event: MessageEvent): void {
    if (this.intentionalStop || this.socket !== socket) return;
    if (typeof event.data === "string") {
      let message;
      try {
        message = parsePcm16ControlMessage(event.data);
      } catch (error) {
        this.callbacks.onError(
          error instanceof Error ? error.message : "Voice service sent an invalid control message.",
        );
        this.stop();
        return;
      }

      if (message.type === "ready") {
        this.readyResolve?.(message);
      } else if (message.type === "tts_start") {
        this.ttsEnded = false;
        this.callbacks.onSpeakingChange(true);
      } else if (message.type === "tts_end") {
        this.ttsEnded = true;
        this.finishSpeakingWhenDrained();
      } else if (message.type === "interruption") {
        this.clearPlayback();
        this.callbacks.onSpeakingChange(false);
      } else if (message.type === "error") {
        this.readyReject?.(new Error(message.message));
        this.callbacks.onError(message.message, {
          code: message.code,
          recoverable: message.recoverable,
        });
        this.stop();
      }
      return;
    }

    if (event.data instanceof ArrayBuffer) {
      this.playAudio(event.data);
      return;
    }

    if (event.data instanceof Blob) {
      void event.data.arrayBuffer().then((audio) => {
        if (this.intentionalStop || this.socket !== socket) return;
        this.playAudio(audio);
      });
    }
  }

  private playAudio(audio: ArrayBuffer): void {
    try {
      const samples = decodePcm16Le(audio);
      const context = this.audioContext;
      if (!context) throw new Error("Received voice audio before audio playback was ready.");

      const buffer = context.createBuffer(1, samples.length, 24000);
      buffer.copyToChannel(samples, 0);
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      const startAt = Math.max(context.currentTime + 0.02, this.nextPlaybackTime);
      source.onended = () => {
        this.playbackSources.delete(source);
        this.finishSpeakingWhenDrained();
      };
      this.playbackSources.add(source);
      source.start(startAt);
      this.nextPlaybackTime = startAt + buffer.duration;
    } catch (error) {
      this.callbacks.onError(
        error instanceof Error ? error.message : "Could not play audio from the voice service.",
      );
      this.stop();
    }
  }

  private finishSpeakingWhenDrained(): void {
    if (this.ttsEnded && this.playbackSources.size === 0) {
      this.nextPlaybackTime = 0;
      this.callbacks.onSpeakingChange(false);
    }
  }

  private clearPlayback(): void {
    this.ttsEnded = false;
    this.nextPlaybackTime = 0;
    for (const source of this.playbackSources) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        // Source may have already ended.
      }
      try {
        source.disconnect();
      } catch {
        // Ignore already disconnected sources.
      }
    }
    this.playbackSources.clear();
  }

  private handleClose(socket: WebSocket): void {
    if (this.socket !== socket) return;
    this.socket = null;
    this.readyReject?.(new Error("Voice service closed the connection."));
    this.clearPlayback();
    if (!this.intentionalStop) {
      this.releaseCapture(false);
      this.callbacks.onDisconnected();
    }
  }

  private releaseCapture(suppressCloseError: boolean): void {
    this.captureStarted = false;
    if (this.captureNode) {
      this.captureNode.port.onmessage = null;
      this.captureNode.port.close();
      this.captureNode.disconnect();
      this.captureNode = null;
    }
    if (this.mediaSource) {
      this.mediaSource.disconnect();
      this.mediaSource = null;
    }
    this.stream?.getTracks().forEach((track) => track.stop());
    this.stream = null;

    const audioContext = this.audioContext;
    this.audioContext = null;
    if (audioContext && audioContext.state !== "closed") {
      void audioContext.close().catch(() => {
        if (!suppressCloseError && !this.intentionalStop) {
          this.callbacks.onError("The browser could not close the audio context cleanly.");
        }
      });
    }
  }
}
