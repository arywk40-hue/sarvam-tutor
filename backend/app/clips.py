"""Cuts half a minute out of a class recording, before anything is paid. Dubbing is billed by the second, so the length is
measured and cut here: neither the browser nor the length written in the file is trusted."""

import io
from dataclasses import dataclass
from typing import BinaryIO

import av

from app.errors import AppError

CLIP_SECONDS = 30
EARLIER_SECONDS = 10  # a video can only be cut at a full picture, which can be a little before the moment asked for
MIN_SECONDS = 2
MAX_FILE_MB = 100
# Only plain recordings. FFmpeg also knows playlists, which name other files and addresses to open.
OPTIONS = {"format_whitelist": "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav,mp3,aac,ogg,flac,avi", "protocol_whitelist": "file"}
UNREADABLE = "This recording could not be read. Use an MP4, MOV, WebM, MP3, M4A or WAV file."


@dataclass(frozen=True)
class Clip:
    data: bytes
    name: str
    video: bool


def cut(file: BinaryIO, start: float) -> Clip:
    try:
        with av.open(file, "r", options=OPTIONS) as source:
            if not source.streams.audio:
                raise AppError(422, "no_sound", "This recording has no sound, so there is nothing to translate.")
            moving = any("attached_pic" not in str(s.disposition) for s in source.streams.video)  # an MP3 can carry a cover picture
            clip = (_copy(source, start) if moving else None) or _sound(source, start)
    except (av.FFmpegError, ValueError) as e:
        raise AppError(422, "bad_clip", UNREADABLE) from e
    if clip is None:
        raise AppError(422, "clip_empty", "There is nothing to hear from that moment on. Choose an earlier one.")
    return clip


def _seek(source, start: float) -> None:
    source.seek(int(start * av.time_base) + (source.start_time or 0))


def _copy(source, start: float) -> Clip | None:
    """The same pictures and sound, not encoded again: that would take minutes on a small server. None if no full picture is
    near the moment asked for, as in some recordings made by a browser. The sound alone is used then."""
    picture, sound = source.streams.video[0], source.streams.audio[0]
    mp4 = "mp4" in source.format.name
    asked = (source.start_time or 0) / av.time_base + start
    _seek(source, start)
    out, began, last = io.BytesIO(), None, 0.0
    with av.open(out, "w", format="mp4" if mp4 else "matroska") as target:
        to = {s.index: target.add_stream_from_template(s) for s in (picture, sound)}
        done: set[int] = set()
        for packet in source.demux(picture, sound):
            if packet.size == 0 or packet.pts is None:
                continue
            at = float(packet.pts * packet.time_base)
            if began is None:
                if at > asked + 2:
                    break
                if packet.stream.index != picture.index or not packet.is_keyframe or at < asked - EARLIER_SECONDS:
                    continue
                began, end = at, max(asked, at) + CLIP_SECONDS
            if at < began:
                continue
            if at >= end:
                done.add(packet.stream.index)
                if len(done) == 2:
                    break
                continue
            shift = round(began / packet.time_base)
            packet.pts -= shift
            if packet.dts is not None:
                packet.dts -= shift
            if packet.stream.index == sound.index:
                last = max(last, at - began)
            packet.stream = to[packet.stream.index]
            target.mux(packet)
        if began is None or last < MIN_SECONDS:
            return None
    return Clip(out.getvalue(), "clip.mp4" if mp4 else "clip.mkv", True)


def _sound(source, start: float) -> Clip | None:
    rate, first = 16_000, (source.start_time or 0) / av.time_base + start
    _seek(source, start)
    out, left = io.BytesIO(), CLIP_SECONDS * rate
    resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
    with av.open(out, "w", format="wav") as target:
        track = target.add_stream("pcm_s16le", rate=rate, layout="mono")
        for frame in source.decode(source.streams.audio[0]):
            if frame.time is not None and frame.time + frame.samples / frame.sample_rate <= first:
                continue
            for part in resampler.resample(frame):
                left -= part.samples
                part.pts = None
                target.mux(track.encode(part))
            if left <= 0:
                break
        target.mux(track.encode(None))
    if CLIP_SECONDS * rate - left < MIN_SECONDS * rate:
        return None
    return Clip(out.getvalue(), "clip.wav", False)
