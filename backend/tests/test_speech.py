from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.sarvam import SarvamClient
from tests.fakes import PAGE_1, FakeSarvam, make_pdf


def asked(speech):
    c = TestClient(create_app(Settings(), speech))
    doc = c.post("/api/documents", files={"file": ("n.pdf", make_pdf(PAGE_1), "application/pdf")}).json()["id"]
    q = c.post(f"/api/documents/{doc}/questions", json={}).json()["id"]
    return c, f"/api/documents/{doc}/questions/{q}/answer"


def send(c, url, data=b"audio", kind="audio/webm;codecs=opus"):
    return c.post(url, files={"audio": ("a", data, kind)})


def test_answer_returns_transcript_and_strips_codecs():
    speech = FakeSarvam()
    r = send(*asked(speech))
    assert r.json() == {"transcript": "Loss diverge हो सकता है।", "language": "hi-IN"}
    assert speech.used == [("transcribe", b"audio", "audio/webm")]


@pytest.mark.parametrize("data,kind,status,code", [
    (b"", "audio/webm", 422, "empty_audio"), (b"x", "text/html", 415, "bad_audio_type"),
    (b"x" * (5 * 1024 * 1024 + 1), "audio/mp4", 413, "audio_too_large"),
])
def test_unusable_audio_spends_nothing(data, kind, status, code):
    speech = FakeSarvam()
    r = send(*asked(speech), data, kind)
    assert (r.status_code, r.json()["error"]["code"]) == (status, code) and not speech.used


def test_silence_is_reported():
    assert send(*asked(FakeSarvam(heard=""))).json()["error"]["code"] == "no_speech"


def test_unknown_question_spends_nothing():
    speech = FakeSarvam()
    c, url = asked(speech)
    assert send(c, url.replace("/questions/", "/questions/x")).status_code == 404 and not speech.used


def saaras(result):
    speech, seen = SarvamClient(Settings(api_key="test-key")), {}

    def call(**kw):
        seen.update(kw)
        if isinstance(result, Exception):
            raise result
        return result
    speech._client = SimpleNamespace(speech_to_text=SimpleNamespace(transcribe=call))
    return speech, seen


def test_saaras_request():
    speech, seen = saaras(SimpleNamespace(transcript=" hi ", language_code="en-IN"))
    assert speech.transcribe(b"x", "audio/mp4").text == "hi"
    assert (seen["model"], seen["mode"], seen["file"]) == ("saaras:v4", "codemix", ("answer.mp4", b"x", "audio/mp4"))


@pytest.mark.parametrize("status,body,code", [
    (400, {"error": {"message": "Audio duration exceeds the maximum limit of 30 seconds"}}, "too_long"),
    (400, {"error": {"message": "Failed to read the file"}}, "bad_audio"),
    (402, None, "no_credits"), (403, None, "bad_key"), (429, None, "rate_limited"),
])
def test_saaras_errors(status, body, code):
    with pytest.raises(AppError) as e:
        saaras(ApiError(status_code=status, body=body))[0].transcribe(b"x", "audio/webm")
    assert e.value.code == code


def test_dictate_request():
    speech, seen = SarvamClient(Settings(api_key="test-key")), {}
    speech._client = SimpleNamespace(dictate=SimpleNamespace(
        transcribe=lambda **kw: seen.update(kw) or SimpleNamespace(text=" What is entropy? ", transcript="um what is entropy", language_code="en-IN")))
    assert speech.dictate(b"x", "audio/webm", "n" * 90_000).text == "What is entropy?"
    assert seen["file"] == ("question.webm", b"x", "audio/webm") and len(seen["context"]["reference"]) == 20_000


def test_no_key():
    with pytest.raises(AppError) as e:
        SarvamClient(Settings()).transcribe(b"x", "audio/webm")
    assert e.value.code == "no_key"


def test_question_is_spoken_once_and_cached():
    speech = FakeSarvam()
    c, url = asked(speech)
    for _ in range(2):
        r = c.get(url.replace("/answer", "/speech"))
        assert (r.content, r.headers["content-type"]) == (b"mp3", "audio/mpeg")
    assert len(speech.used) == 1 and speech.used[0][2] == "en-IN"


def test_bulbul_request():
    speech, seen = SarvamClient(Settings(api_key="test-key")), {}
    speech._client = SimpleNamespace(text_to_speech=SimpleNamespace(
        convert=lambda **kw: seen.update(kw) or SimpleNamespace(audios=["bXAz"])))
    assert speech.speak("x", "hi-IN") == b"mp3"
    assert (seen["model"], seen["language_code"], seen["speaker"]) == ("bulbul:v4-flash", "hi-IN", "ishita_hi_edtech")


def test_a_lesson_can_have_its_own_voice_and_falls_back():
    speech, used = SarvamClient(Settings(api_key="test-key", lesson_tts_model="other-voice")), []
    def convert(**kw):
        used.append(kw["model"])
        if kw["model"] == "other-voice" and "fail" in kw["text"]:
            raise ApiError(status_code=403, body="no access")
        return SimpleNamespace(audios=["bXAz"])
    speech._client = SimpleNamespace(text_to_speech=SimpleNamespace(convert=convert))
    assert speech.speak("x", "hi-IN", lesson=True) == speech.speak("x", "hi-IN") == speech.speak("fail", "hi-IN", lesson=True) == b"mp3"
    assert speech.speak("long " * 101, "hi-IN", lesson=True) == b"mp3"
    usual = Settings.tts_model
    assert used == ["other-voice", usual, "other-voice", usual, usual]
