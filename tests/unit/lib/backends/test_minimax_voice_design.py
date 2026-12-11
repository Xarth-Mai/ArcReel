import io
import json
import wave

import httpx2 as httpx
import pytest

from lib.backends.audio_backends import minimax_voice_design as module
from lib.backends.audio_backends.base import AudioSynthesisRequest


@pytest.mark.asyncio
async def test_tokenhub_voice_design_uses_preview_only(monkeypatch, tmp_path):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x00" * 48000)

    def respond(request):
        assert str(request.url) == "https://example.com/v1/wand/minimax-tts/sync_design"
        assert request.headers["authorization"] == "Bearer test-key"
        assert json.loads(request.content) == {
            "model": "minimax-voice-design",
            "prompt": "Warm voice with clear consonants",
            "preview_text": "试听文本。",
            "output_format": "hex",
        }
        return httpx.Response(
            200,
            json={
                "voice_id": "unused-design-id",
                "base_resp": {"status_code": 0},
                "trial_audio": buffer.getvalue().hex(),
                "usage": {"total_token": 170},
            },
            headers={"x-request-id": "request-1"},
        )

    monkeypatch.setattr(
        module, "artifact_http_client", lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(respond))
    )
    backend = module.MiniMaxVoiceDesignBackend(
        api_key="test-key", base_url="https://example.com/v1", name="tokenhub", model=module.VOICE_DESIGN_MODEL
    )
    path = tmp_path / "candidate.wav"
    with pytest.raises(ValueError, match="preset voice"):
        await backend.synthesize(AudioSynthesisRequest("试听文本。", path, "preset", voice_design_prompt="description"))
    result = await backend.synthesize(
        AudioSynthesisRequest("试听文本。", path, "", voice_design_prompt="Warm voice with clear consonants")
    )
    assert result.provider_request_id == "request-1"
    assert result.audio_output_tokens == 170
    with wave.open(str(path), "rb") as wav:
        assert wav.getnframes() / wav.getframerate() == 3
