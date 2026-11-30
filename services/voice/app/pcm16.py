"""Versioned raw PCM audio framing for the browser WebSocket transport."""

import json
from collections.abc import Awaitable, Callable

from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
    OutputTransportMessageFrame,
)
from pipecat.serializers.base_serializer import FrameSerializer


PCM16_PROTOCOL = "retaivo.pcm16.v1"
INPUT_SAMPLE_RATE_HZ = 16000
OUTPUT_SAMPLE_RATE_HZ = 24000
AUDIO_CHANNELS = 1
INPUT_FRAME_DURATION_MS = 20
INPUT_FRAME_SAMPLES = INPUT_SAMPLE_RATE_HZ * INPUT_FRAME_DURATION_MS // 1000
INPUT_FRAME_BYTES = INPUT_FRAME_SAMPLES * 2
OUTPUT_AUDIO_FORMAT = "pcm_s16le"

_CONTROL_TYPES = {"ready", "tts_start", "tts_end", "interruption", "error"}
ProtocolErrorHandler = Callable[[str, str], Awaitable[None]]


def ready_message() -> dict[str, object]:
    """Return the negotiated v1 media settings sent after WebSocket accept."""
    return {
        "type": "ready",
        "protocol": PCM16_PROTOCOL,
        "input": {
            "encoding": OUTPUT_AUDIO_FORMAT,
            "sample_rate_hz": INPUT_SAMPLE_RATE_HZ,
            "channels": AUDIO_CHANNELS,
            "frame_duration_ms": INPUT_FRAME_DURATION_MS,
            "frame_samples": INPUT_FRAME_SAMPLES,
            "frame_bytes": INPUT_FRAME_BYTES,
        },
        "output": {
            "encoding": OUTPUT_AUDIO_FORMAT,
            "sample_rate_hz": OUTPUT_SAMPLE_RATE_HZ,
            "channels": AUDIO_CHANNELS,
            "framing": "one-websocket-binary-message-per-pipecat-audio-frame",
        },
    }


class Pcm16FrameSerializer(FrameSerializer):
    """Serialize Pipecat audio and versioned control messages over WebSocket."""

    def __init__(self, on_protocol_error: ProtocolErrorHandler | None = None) -> None:
        super().__init__()
        self._on_protocol_error = on_protocol_error

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, OutputAudioRawFrame):
            if frame.sample_rate != OUTPUT_SAMPLE_RATE_HZ or frame.num_channels != AUDIO_CHANNELS:
                raise ValueError("Pipecat output audio does not match the PCM16 v1 format.")
            if not frame.audio or len(frame.audio) % 2:
                raise ValueError("PCM16 output audio must contain complete 16-bit samples.")
            return frame.audio

        if isinstance(frame, OutputTransportMessageFrame):
            message = frame.message
            if isinstance(message, dict) and message.get("type") in _CONTROL_TYPES:
                return json.dumps(message, separators=(",", ":"), ensure_ascii=False)
            return None

        if isinstance(frame, InterruptionFrame):
            return json.dumps({"type": "interruption"}, separators=(",", ":"))

        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if not isinstance(data, bytes):
            await self._reject(
                "UNEXPECTED_TEXT_FRAME",
                "PCM16 v1 accepts binary audio frames from the client.",
            )
            return None

        if len(data) != INPUT_FRAME_BYTES:
            await self._reject(
                "INVALID_AUDIO_FRAME",
                "Expected one 20 ms mono PCM16 input frame.",
            )
            return None

        return InputAudioRawFrame(
            audio=data,
            sample_rate=INPUT_SAMPLE_RATE_HZ,
            num_channels=AUDIO_CHANNELS,
        )

    async def _reject(self, code: str, message: str) -> None:
        if self._on_protocol_error is not None:
            await self._on_protocol_error(code, message)
