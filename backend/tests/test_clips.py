"""Half a minute of a class recording in another language. No network and no credits."""

import io
from types import SimpleNamespace

import av
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sarvamai.core.api_error import ApiError

from app.clips import Clip, cut
from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.sarvam import SarvamClient
from tests.fakes import FakeSarvam

RATE, FPS = 16_000, 10


def recording(seconds: float, form="mp4", video="h264", sound="aac", every=20) -> io.BytesIO:
    """A film with a full picture every `every` pictures, or only sound without `video`."""
    out = io.BytesIO()
    with av.open(out, "w", format=form) as film:
        pictures = film.add_stream(video, rate=FPS, width=64, height=48, pix_fmt="yuv420p", options={"g": str(every)}) if video else None
        voice = film.add_stream(sound, rate=RATE, layout="mono") if sound else None
        if pictures:
            for n in range(int(seconds * FPS)):
                frame = av.VideoFrame(64, 48, "yuv420p")
                for plane in frame.planes:
                    plane.update(bytes(plane.buffer_size))
                frame.pts = n
                film.mux(pictures.encode(frame))
            film.mux(pictures.encode(None))
        if voice:
            size = 1024
            for n in range(int(seconds * RATE / size)):
                part = av.AudioFrame("fltp" if sound == "aac" else "s16", "mono", size)
                part.planes[0].update(bytes(part.planes[0].buffer_size))
                part.sample_rate, part.pts = RATE, n * size
                film.mux(voice.encode(part))
            film.mux(voice.encode(None))
    out.seek(0)
    return out


def length(clip: Clip) -> float:
    with av.open(io.BytesIO(clip.data)) as film:
        return max(float((p.pts + (p.duration or 0)) * p.time_base) for p in film.demux(audio=0) if p.size and p.pts is not None)


@pytest.mark.parametrize("start,most", [(0, 30.2), (50, 32.5)])
def test_a_long_film_is_cut_before_it_is_paid(start, most):
    clip = cut(recording(120), start)
    assert clip.video and clip.name == "clip.mp4" and 29 < length(clip) < most


def test_a_long_sound_recording_is_cut_too():
    clip = cut(recording(120, "wav", None, "pcm_s16le"), 60)
    assert not clip.video and 29.5 < length(clip) < 30.2


def test_a_film_without_a_full_picture_nearby_keeps_its_sound():
    clip = cut(recording(60, every=9999), 40)
    assert not clip.video and 19 < length(clip) < 21


@pytest.mark.parametrize("film,start,code", [
    (lambda: recording(5, sound=None), 0, "no_sound"), (lambda: recording(5), 60, "clip_empty"),
    (lambda: recording(1), 0, "clip_empty"), (lambda: io.BytesIO(b"not a film" * 50), 0, "bad_clip"), (lambda: io.BytesIO(b""), 0, "bad_clip"),
    (lambda: io.BytesIO(b"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nfile:///etc/hosts\n#EXT-X-ENDLIST\n"), 0, "bad_clip"),
])
def test_unusable_recordings(film, start, code):
    with pytest.raises(AppError) as e:
        cut(film(), start)
    assert e.value.code == code


# --- Over HTTP ---

def send(c, film, **form):
    return c.post("/api/clips", files={"file": ("class.mp4", film, "video/mp4")}, data={"language": "hi", **form})


def test_a_clip_from_start_to_finish():
    sarvam = FakeSarvam()
    c = TestClient(create_app(Settings(), sarvam))
    r = send(c, recording(40), start="5")
    name = r.json()["id"]
    assert r.status_code == 201 and r.json()["video"] and name.startswith("job-12345678.")
    [(what, clip, language)] = sarvam.used
    assert (what, language) == ("dub", "hi-IN") and length(clip) < 33
    assert c.get(f"/api/clips/{name}").json() == {"state": "ready", "progress": 100, "subtitles": True}
    film, text = (c.get(f"/api/clips/{name}/{part}") for part in ("media", "subtitles"))
    assert (film.content, film.headers["content-type"]) == (b"video", "video/mp4")
    assert text.content == b"WEBVTT" and text.headers["content-type"].startswith("text/vtt")


def test_only_so_many_clips_a_day_and_a_bad_file_does_not_count():
    sarvam = FakeSarvam()
    c = TestClient(create_app(Settings(clips_per_day=2), sarvam))
    codes = [send(c, film).status_code for film in (b"x", recording(5), recording(5), recording(5))]
    assert codes == [422, 201, 201, 429] and len(sarvam.used) == 2


def test_an_unknown_language_or_moment_spends_nothing():
    sarvam = FakeSarvam()
    c = TestClient(create_app(Settings(), sarvam))
    assert {send(c, recording(5), language="fr").status_code, send(c, recording(5), start="-1").status_code} == {422} and not sarvam.used


# --- What Sarvam is sent, and what it answers ---

def studio(live="completed", exports=(), started=None):
    seen = {}

    def start(job_id):
        seen["started"] = job_id
        if started:
            raise started
    client = SarvamClient(Settings(api_key="test-key"))
    client._client = SimpleNamespace(dubbing=SimpleNamespace(
        create=lambda **kw: seen.update(kw) or SimpleNamespace(data=SimpleNamespace(job_id="job", upload_url="https://up")),
        upload=lambda url, file, content_type: seen.update(url=url, sent=file.read(), kind=content_type), start=start,
        get_live_status=live if callable(live) else lambda job_id: SimpleNamespace(data=SimpleNamespace(status=live, progress=40, error_message="x")),
        get_export_status=lambda job_id, limit: SimpleNamespace(data=SimpleNamespace(exports=list(exports)))))
    return client, seen


def test_dubbing_request_does_not_copy_the_teachers_voice():
    client, seen = studio()
    assert client.dub(Clip(b"film", "clip.mp4", True), "od-IN") == "job"
    assert seen["voice_cloning"] is False and seen["voice_id"] and seen["target_language_codes"] == ["or-IN"]
    assert (seen["export_options"], seen["sent"], seen["kind"], seen["started"]) == (["video", "vtt"], b"film", "video/mp4", "job")


def test_a_start_reply_that_the_sdk_does_not_know_still_started_the_job():
    class Reply(BaseModel):
        job_id: str
    try:
        Reply.model_validate({})
    except ValueError as e:
        assert studio(started=e)[0].dub(Clip(b"x", "clip.wav", False), "hi-IN") == "job"


def made(kind, status="completed"):
    return SimpleNamespace(export_type=kind, status=status, download_url=f"https://{kind}" if status == "completed" else None)


@pytest.mark.parametrize("live,exports,state,media", [
    ("queued", [], "working", ""), ("completed", [], "working", ""), ("completed", [made("video"), made("vtt", "in_progress")], "working", ""),
    ("completed", [made("video"), made("vtt")], "ready", "https://video"), ("completed", [made("audio"), made("vtt", "failed")], "ready", "https://audio"),
    ("completed", [made("video", "failed")], "failed", ""), ("failed", [], "failed", ""),
])
def test_job_states(live, exports, state, media):
    dub = studio(live, exports)[0].dubbed("job")
    assert (dub.state, dub.media) == (state, media)


def test_a_job_that_is_gone():
    def gone(job_id):
        raise ApiError(status_code=404, body="no")
    with pytest.raises(AppError) as e:
        studio(gone)[0].dubbed("job")
    assert e.value.code == "clip_gone"
