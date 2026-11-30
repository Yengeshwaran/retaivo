"""Pipecat voice pipeline configuration (current PipelineWorker / WorkerRunner API).

All provider model configurations are passed inside `settings=...`. Sarvam
server-side VAD owns live turn boundaries, and Pipecat's external turn
strategies resolve Sarvam's proposed start/stop frames without a competing
local VAD.
"""

from dataclasses import dataclass
from typing import Any

from app.config import BULBUL_V4_VOICES, Settings


@dataclass(frozen=True)
class VoicePipelineSpec:
    """Declarative Pipecat + Sarvam configuration verified against v1.14+ rules."""

    stt_model: str = "saaras:v4"
    stt_endpointing: str = "vad"
    stt_sample_rate: int = 16000
    stt_stream_type: str = "fast"
    stt_mode: str = "codemix"
    stt_language: str | None = None  # None = auto-detect per utterance in Pipecat
    tts_model: str = "bulbul:v4-flash"
    tts_min_buffer_size: int = 30
    tts_sample_rate: int = 24000
    user_idle_timeout: int = 12
    user_turn_stop_timeout: int = 3
    enable_metrics: bool = True
    use_silero_vad: bool = False  # Never compete with Sarvam server-side VAD


def build_pipeline_config(
    settings: Settings,
    language: str,
    keyterms: list[str] | None = None,
) -> dict[str, Any]:
    """Return the exact constructor/settings kwargs for Pipecat Sarvam services."""
    spec = VoicePipelineSpec()
    clipped_keyterms = [term[:64] for term in (keyterms or [])[:50]]
    tts_voice = BULBUL_V4_VOICES.get(language, BULBUL_V4_VOICES["en-IN"])
    return {
        "spec": spec,
        "stt_kwargs": {
            "endpointing": spec.stt_endpointing,
            "sample_rate": spec.stt_sample_rate,
            "keyterms": clipped_keyterms,
            "settings": {
                "model": spec.stt_model,
                "language": spec.stt_language,
                "mode": spec.stt_mode,
                "stream_type": spec.stt_stream_type,
            },
        },
        "tts_kwargs": {
            "sample_rate": spec.tts_sample_rate,
            "settings": {
                "model": spec.tts_model,
                "language": language,
                "voice": tts_voice,
                "min_buffer_size": spec.tts_min_buffer_size,
            },
        },
        "turn_strategy": {
            "class": "ExternalUserTurnStrategies",
            "owner": "sarvam_server_vad",
        },
        "pipeline_params": {
            "audio_in_sample_rate": spec.stt_sample_rate,
            "audio_out_sample_rate": spec.tts_sample_rate,
            "enable_metrics": spec.enable_metrics,
        },
        "worker_api": ("PipelineWorker", "WorkerRunner"),
    }


def create_pipecat_worker(
    transport: Any,
    settings: Settings,
    language: str,
    keyterms: list[str] | None = None,
    extra_processors: list[Any] | None = None,
    post_tts_processors: list[Any] | None = None,
) -> tuple[Any, Any]:
    """Instantiate PipelineWorker and WorkerRunner when live keys & Pipecat are available."""
    if settings.is_demo_mode or not settings.sarvam_api_key:
        raise RuntimeError("Live Pipecat pipeline is disabled in demo mode or when SARVAM_API_KEY is missing.")

    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.worker import PipelineParams, PipelineWorker
    from pipecat.services.sarvam.stt import SarvamRealtimeSTTService
    from pipecat.services.sarvam.tts import SarvamTTSService
    from pipecat.turns.user_turn_processor import UserTurnProcessor
    from pipecat.turns.user_turn_strategies import ExternalUserTurnStrategies
    from pipecat.workers.runner import WorkerRunner

    api_key = settings.sarvam_api_key.get_secret_value()
    cfg = build_pipeline_config(settings=settings, language=language, keyterms=keyterms)

    stt = SarvamRealtimeSTTService(
        api_key=api_key,
        endpointing=cfg["stt_kwargs"]["endpointing"],
        sample_rate=cfg["stt_kwargs"]["sample_rate"],
        keyterms=cfg["stt_kwargs"]["keyterms"],
        settings=SarvamRealtimeSTTService.Settings(**cfg["stt_kwargs"]["settings"]),
    )
    tts = SarvamTTSService(
        api_key=api_key,
        sample_rate=cfg["tts_kwargs"]["sample_rate"],
        settings=SarvamTTSService.Settings(**cfg["tts_kwargs"]["settings"]),
    )
    # SarvamRealtimeSTTService with endpointing="vad" emits proposed turn
    # frames. Resolve those frames here; a local MinWords/VAD strategy would
    # override the provider's recommended external strategy and compete with it.
    turn_processor = UserTurnProcessor(
        user_turn_strategies=ExternalUserTurnStrategies(),
        user_turn_stop_timeout=cfg["spec"].user_turn_stop_timeout,
        user_idle_timeout=cfg["spec"].user_idle_timeout,
    )

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            turn_processor,
            *(extra_processors or []),
            tts,
            *(post_tts_processors or []),
            transport.output(),
        ]
    )
    worker = PipelineWorker(pipeline, params=PipelineParams(**cfg["pipeline_params"]))
    runner = WorkerRunner(handle_sigint=False)
    return worker, runner

