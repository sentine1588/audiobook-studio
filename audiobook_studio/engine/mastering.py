"""FFmpeg media processing and chapter verification."""
import json
import subprocess
import wave

from .studio_platform import CONSOLE_FLAGS
from .speech import RATE


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-y", *map(str, args)], check=True, creationflags=CONSOLE_FLAGS)


def music_loop(source, temp, music_lufs):
    normalized = temp/"music_normalized.wav"
    ffmpeg("-i", source, "-vn", "-af",
           f"loudnorm=I={music_lufs}:TP=-6:LRA=11,aresample=48000",
           "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", normalized)
    with wave.open(str(normalized), "rb") as w:
        seconds = w.getnframes()/w.getframerate()
    if seconds < 2:
        raise ValueError("Choose music at least two seconds long.")
    # Create a seamless repeating section. The last few seconds blend into
    # the track's beginning; the loop starts immediately after that blend.
    fade = min(4., seconds/4)
    end = seconds-fade
    loop = temp/"music_loop.wav"
    filters = (
        f"[0:a]asplit=3[middle][tail][head];"
        f"[middle]atrim=start={fade:.6f}:end={end:.6f},asetpts=PTS-STARTPTS[m];"
        f"[tail]atrim=start={end:.6f},asetpts=PTS-STARTPTS[t];"
        f"[head]atrim=end={fade:.6f},asetpts=PTS-STARTPTS[h];"
        f"[t][h]acrossfade=d={fade:.6f}:c1=tri:c2=tri[x];"
        f"[m][x]concat=n=2:v=0:a=1[out]"
    )
    ffmpeg("-i", normalized, "-filter_complex", filters, "-map", "[out]",
           "-c:a", "pcm_s16le", loop)
    return loop


def verify(path, expected, duration):
    result = subprocess.check_output(["ffprobe", "-v", "error", "-show_chapters",
                                      "-show_format", "-show_streams", "-of", "json", str(path)], creationflags=CONSOLE_FLAGS)
    info = json.loads(result)
    chapters = info.get("chapters", [])
    if len(chapters) != len(expected):
        raise RuntimeError(f"Expected {len(expected)} chapter markers, got {len(chapters)}")
    if [c.get("tags", {}).get("title") for c in chapters] != [f"Chapter {n}" for n, _, _ in expected]:
        raise RuntimeError("Chapter marker order mismatch")
    actual = float(info["format"]["duration"])
    if abs(actual-duration) > 1.0:
        raise RuntimeError(f"Output duration mismatch: {actual:.3f} vs {duration:.3f}s")
    if not any(s.get("codec_type") == "audio" for s in info["streams"]):
        raise RuntimeError("Output contains no audio")
    for c, (_, start, end) in zip(chapters, expected):
        if abs(float(c["start_time"])-start/RATE) > .03 or abs(float(c["end_time"])-end/RATE) > .04:
            raise RuntimeError("Chapter timestamps differ from the assembled audio")
