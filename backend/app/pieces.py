"""Speech-to-text takes up to 30 seconds at a time, and a full viva answer can be longer. A long recording is cut where the
student pauses, so that no word is split, and each piece is written down on its own."""

import io
import wave
from array import array

import av

from app.clips import OPTIONS
from app.errors import AppError

RATE = 16_000
WHOLE = 29        # seconds: up to here the recording goes as it is
FIRST, LAST = 18, 28  # a piece ends at the quietest moment between these two
LONGEST = 95      # the browser stops at 90
PAUSE = 15        # a pause is this many steps of 20 ms, as one quiet step can be inside a word
STEP = RATE // 50


def pieces(audio: bytes) -> list[bytes] | None:
    """WAV pieces of a long recording. None if it is short, or can't be read here: then it is sent as it is."""
    try:
        sound = _samples(audio)
    except (av.FFmpegError, ValueError):
        return None
    if len(sound) > LONGEST * RATE:
        raise AppError(422, "too_long", "The recording is too long. Keep it under 90 seconds.")
    if len(sound) <= WHOLE * RATE:
        return None
    parts = []
    while len(sound) > LAST * RATE:
        at = _pause(sound)
        parts.append(_wav(sound[:at]))
        sound = sound[at:]
    return [*parts, _wav(sound)]


def _samples(audio: bytes) -> array:
    sound = array("h")
    resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
    with av.open(io.BytesIO(audio), "r", options=OPTIONS) as source:
        if not source.streams.audio:
            raise ValueError("no sound")
        for frame in source.decode(source.streams.audio[0]):
            for part in resampler.resample(frame):
                sound.frombytes(bytes(part.planes[0])[:part.samples * 2])  # a plane can be longer than its sound
            if len(sound) > LONGEST * RATE:  # a small file can hold hours of silence
                break
    return sound


def _pause(sound: array) -> int:
    """The middle of the quietest 0.3 seconds. At least two seconds are left for the next piece."""
    first, last = FIRST * RATE, min(LAST * RATE, len(sound) - 2 * RATE)
    loud = [sum(map(abs, sound[i:i + STEP])) for i in range(first, last, STEP)]
    quietest = min(range(len(loud) - PAUSE + 1), key=lambda i: sum(loud[i:i + PAUSE]))
    return first + (quietest + PAUSE // 2) * STEP


def _wav(sound: array) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(sound.tobytes())
    return out.getvalue()
