"""TokenHub MiniMax voice design, producing only the audition recording."""

import asyncio
import subprocess

from lib.backends.artifact_download_guard import artifact_http_client
from lib.backends.audio_backends.base import AudioCapability, AudioSynthesisRequest, AudioSynthesisResult, VoiceOption
from lib.backends.backend_runtime import SYNC_SUBMIT_TIMEOUT_SECONDS, submit_post
from lib.backends.minimax_shared import minimax_headers, minimax_text_base_url
from lib.backends.transport_layer import TransportLayer
from lib.infra.async_thread import run_noninterruptible_sync
from lib.infra.ffmpeg import ffmpeg_executable
from lib.speech.audio_utils import AUDIO_REFERENCE_MAX_BYTES

VOICE_DESIGN_ENDPOINT = "minimax-voice-design"
VOICE_DESIGN_MODEL = "minimax-voice-design"
VOICE_DESIGN_PATH = "/wand/minimax-tts/sync_design"


class MiniMaxVoiceDesignBackend:
    @property
    def capabilities(self) -> set[AudioCapability]:
        return {AudioCapability.VOICE_DESIGN}

    def __init__(
        self, *, api_key: str, base_url: str, name: str, model: str, transport_layer: TransportLayer | None = None
    ) -> None:
        self._api_key = api_key
        self._url = minimax_text_base_url(base_url) + VOICE_DESIGN_PATH
        self.name = name
        self.model = model
        self._transport_layer = transport_layer

    def list_voices(self) -> list[VoiceOption]:
        return []

    async def synthesize(self, request: AudioSynthesisRequest) -> AudioSynthesisResult:
        if not request.voice_design_prompt or request.voice or request.speed is not None:
            raise ValueError("Voice Design requires a description and does not accept a preset voice or speed")
        if not request.text.strip() or len(request.text) > 500:
            raise ValueError("Voice Design preview text must contain 1–500 characters")
        ffmpeg = await asyncio.to_thread(ffmpeg_executable)
        payload = {
            "model": self.model,
            "prompt": request.voice_design_prompt,
            "preview_text": request.text,
            "output_format": "hex",
        }
        async with artifact_http_client(
            timeout=SYNC_SUBMIT_TIMEOUT_SECONDS, transport_layer=self._transport_layer
        ) as client:
            response = await submit_post(
                lambda: client.post(self._url, json=payload, headers=minimax_headers(self._api_key)),
                provider=self.name,
                include_provider_reason=False,
                log_response_body=False,
                max_attempts=1,
            )

        def decode() -> int | None:
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError("Voice Design returned an invalid response")
            base = body.get("base_resp")
            if not isinstance(base, dict) or base.get("status_code") != 0:
                code = base.get("status_code") if isinstance(base, dict) else None
                status_code = code if type(code) is int else "unknown"
                raise ValueError(f"Voice Design provider status: {status_code}")
            trial = body.get("trial_audio")
            if not isinstance(trial, str) or not 0 < len(trial) <= AUDIO_REFERENCE_MAX_BYTES * 2:
                raise ValueError("Voice Design returned no usable trial_audio")
            preview = bytes.fromhex(trial)
            subprocess.run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "pipe",
                    "-i",
                    "pipe:0",
                    "-map",
                    "0:a:0",
                    "-c:a",
                    "pcm_s16le",
                    "-y",
                    str(request.output_path),
                ],
                input=preview,
                capture_output=True,
                check=True,
                timeout=15,
            )
            usage = body.get("usage")
            tokens = usage.get("total_token") if isinstance(usage, dict) else None
            return tokens if type(tokens) is int and tokens >= 0 else None

        tokens = await run_noninterruptible_sync(decode)
        return AudioSynthesisResult(
            self.name,
            self.model,
            request.text,
            request.output_path,
            audio_output_tokens=tokens,
            provider_request_id=response.headers.get("x-request-id"),
        )
