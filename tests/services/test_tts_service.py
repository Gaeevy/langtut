"""Tests for GCS-backed TTS cache behavior."""

from unittest.mock import Mock

import pytest

from app.config import config
from app.services.tts import TTSService
from app.session_manager import SessionKeys, SessionManager


class FakeBlob:
    """Minimal storage blob fake for invalidation tests."""

    def __init__(self, exists: bool) -> None:
        self._exists = exists
        self.deleted = False

    def exists(self) -> bool:
        return self._exists

    def delete(self) -> None:
        self.deleted = True


class FakeBucket:
    """Capture the requested GCS object name."""

    def __init__(self, blob: FakeBlob) -> None:
        self._blob = blob
        self.requested_name = ""

    def blob(self, name: str) -> FakeBlob:
        self.requested_name = name
        return self._blob


def test_invalidate_cache_deletes_voice_specific_blob(monkeypatch):
    """Invalidation uses the same text/voice/language hash as normal cache reads."""
    blob = FakeBlob(exists=True)
    bucket = FakeBucket(blob)
    service = object.__new__(TTSService)
    service.bucket = bucket
    monkeypatch.setattr(TTSService, "voice_name", property(lambda self: "pt-PT-Voice"))
    monkeypatch.setattr(TTSService, "language_code", property(lambda self: "pt-PT"))

    invalidated = service.invalidate_cache(" olá ", "spreadsheet", "123")

    expected_key = service._get_cache_key(" olá ", "pt-PT-Voice", "pt-PT")
    assert bucket.requested_name == f"spreadsheet/123/{expected_key}.mp3"
    assert invalidated is True
    assert blob.deleted is True


def test_invalidate_cache_treats_missing_blob_as_successful_noop(monkeypatch):
    """Repeated invalidation is idempotent and does not attempt a delete."""
    blob = FakeBlob(exists=False)
    service = object.__new__(TTSService)
    service.bucket = FakeBucket(blob)
    monkeypatch.setattr(TTSService, "voice_name", property(lambda self: "pt-PT-Voice"))
    monkeypatch.setattr(TTSService, "language_code", property(lambda self: "pt-PT"))

    assert service.invalidate_cache("olá", "spreadsheet", "123") is False
    assert blob.deleted is False


@pytest.fixture
def speech(request_context, monkeypatch) -> TTSService:
    monkeypatch.setattr(config, "tts_enabled", False)
    service = TTSService()
    service.enabled = True
    service.tts_client = Mock()
    service.tts_client.synthesize_speech.return_value.audio_content = b"mp3"
    service.bucket = Mock()
    SessionManager.set(SessionKeys.TARGET_LANGUAGE, "pt")
    return service


@pytest.mark.parametrize(
    "scenario", ["disabled", "empty", "hit", "miss", "no_sheet", "upload_error", "synthesis_error"]
)
def test_speech_cache_and_provider_calls(speech, scenario: str) -> None:
    blob = speech.bucket.blob.return_value
    blob.exists.return_value = scenario == "hit"
    blob.download_as_bytes.return_value = b"cached"
    synthesize = speech.tts_client.synthesize_speech
    speech.enabled = scenario != "disabled"
    if scenario == "upload_error":
        blob.upload_from_string.side_effect = OSError
    if scenario == "synthesis_error":
        synthesize.side_effect = OSError
    audio = speech.text_to_speech(
        "" if scenario == "empty" else "olá", "sheet", None if scenario == "no_sheet" else "42"
    )

    if scenario in {"disabled", "empty"}:
        assert audio is None
        synthesize.assert_not_called()
        speech.bucket.blob.assert_not_called()
        return
    if scenario == "hit":
        assert audio == "Y2FjaGVk"
        synthesize.assert_not_called()
        blob.upload_from_string.assert_not_called()
        return
    synthesize.assert_called_once()
    assert synthesize.call_args.kwargs["voice"].language_code == "pt-PT"
    assert audio == (None if scenario == "synthesis_error" else "bXAz")
    if scenario in {"miss", "upload_error"}:
        blob.upload_from_string.assert_called_once_with(b"mp3", content_type="audio/mpeg")
    else:
        blob.upload_from_string.assert_not_called()
    if scenario == "no_sheet":
        speech.bucket.blob.assert_not_called()


def test_voice_change_uses_separate_cache_entries(speech) -> None:
    for language in ("pt", "en"):
        SessionManager.set(SessionKeys.TARGET_LANGUAGE, language)
        speech.bucket.blob.return_value.download_as_bytes.return_value = b"cached"
        speech.text_to_speech("hotel", "sheet", "42")
    first, second = speech.bucket.blob.call_args_list
    assert first != second
