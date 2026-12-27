"""An answer longer than the 30 seconds that speech-to-text takes at a time."""

import io
import math
import wave
from array import array

import av
import pytest

from app.errors import AppError
from app.pieces import LAST, RATE, pieces
from app.sarvam import Transcript
from tests.fakes import FakeSarvam
from tests.test_speech import asked, send

SECOND = [int(9000 * math.sin(i / 9)) for i in range(RATE)]


def spoken(seconds, pauses=()):
    """A steady sound, silent for half a second at each of `pauses`."""
    sound = array("h", SECOND * seconds)
    for p in pauses:
        sound[int(p * RATE):int((p + .5) * RATE)] = array("h", bytes(RATE))
    return sound


def as_file(sound, kind="webm", codec="libopus"):
    """As a browser records it."""
    out = io.BytesIO()
    with av.open(out, "w", format=kind) as target:
        track = target.add_stream(codec, rate=48_000, layout="mono")
        frame = av.AudioFrame(format="s16", layout="mono", samples=len(sound))
        frame.planes[0].update(sound.tobytes() + bytes(frame.planes[0].buffer_size - len(sound) * 2))
        frame.sample_rate = RATE
        change = av.AudioResampler(format="fltp" if codec == "aac" else "s16", layout="mono", rate=48_000, frame_size=track.codec_context.frame_size or 960)
        for f in [*change.resample(frame), *change.resample(None)]:
            target.mux(track.encode(f))
        target.mux(track.encode(None))
    return out.getvalue()


def lengths(parts):
    return [wave.open(io.BytesIO(p)).getnframes() / RATE for p in parts]


@pytest.mark.parametrize("kind,codec", [("webm", "libopus"), ("mp4", "aac")])
def test_a_long_answer_is_cut_at_the_pauses(kind, codec):
    found = lengths(pieces(as_file(spoken(70, pauses=(23, 47)), kind, codec)))
    assert found == pytest.approx([23.25, 24, 22.75], abs=.2)


def test_nothing_is_lost_and_no_piece_is_too_long_without_a_pause():
    found = lengths(pieces(as_file(spoken(90))))
    assert sum(found) == pytest.approx(90, abs=.1) and max(found) <= LAST and min(found) >= 1.9


def test_a_short_or_unreadable_answer_goes_as_it_is():
    assert pieces(as_file(spoken(28))) is None and pieces(b"not a recording") is None and pieces(b"") is None


def test_an_endless_recording_is_refused():
    with pytest.raises(AppError) as e:
        pieces(as_file(spoken(120)))
    assert e.value.code == "too_long"


class Ears(FakeSarvam):
    """Hears how long a piece is, so that the order can be seen."""

    def transcribe(self, audio, content_type):
        assert content_type == "audio/wav"
        n = round(wave.open(io.BytesIO(audio)).getnframes() / RATE)
        return Transcript({23: "Pehla hissa", 24: "", 13: "and the last part of it"}[n], {23: "hi-IN", 24: None, 13: "en-IN"}[n])


def test_the_pieces_are_joined_in_order_and_a_silent_one_is_skipped():
    r = send(*asked(Ears()), as_file(spoken(60, pauses=(23, 47))))
    assert r.json() == {"transcript": "Pehla hissa and the last part of it", "language": "en-IN"}


def test_a_failed_piece_fails_the_answer():
    r = send(*asked(FakeSarvam(heard=AppError(503, "sarvam_down", "Down."))), as_file(spoken(40)))
    assert r.status_code == 503


def test_a_long_silence_is_reported():
    assert send(*asked(FakeSarvam(heard="")), as_file(array("h", bytes(80 * RATE)))).json()["error"]["code"] == "no_speech"
