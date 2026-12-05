"""Write the technical portion of the video delivery audit as CSV."""

import csv
import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

FIELDS = ("unit", "version", "path", "seconds", "width", "height", "fps", "audio", "bytes", "status", "reason")


def audit(root: Path, item: dict, *, ffprobe: str, ffmpeg: str) -> dict:
    row = {field: item[field] for field in ("unit", "version", "path")}
    source = (root / item["path"]).resolve()
    if not source.is_relative_to(root) or not source.is_file():
        return {**row, "status": "blocked", "reason": "missing or outside project"}
    if not ffprobe or not ffmpeg:
        return {**row, "status": "blocked", "reason": "ffprobe or ffmpeg unavailable"}
    try:
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(source)],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        metadata = json.loads(probe.stdout)
        streams = metadata["streams"]
        visual = next(stream for stream in streams if stream["codec_type"] == "video")
        audio = any(stream["codec_type"] == "audio" for stream in streams)
        duration = float(metadata["format"]["duration"])
        fps = float(Fraction(visual["avg_frame_rate"]))
        if not all(math.isfinite(value) and value > 0 for value in (duration, fps)):
            raise ValueError("invalid duration or frame rate")
        row.update(
            seconds=duration,
            width=visual["width"],
            height=visual["height"],
            fps=fps,
            audio=audio,
            bytes=source.stat().st_size,
        )
        decoded = subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-i",
                str(source),
                "-map",
                "0:v",
                "-map",
                "0:a?",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {**row, "status": "blocked", "reason": str(exc)}
    except (subprocess.CalledProcessError, StopIteration, ValueError, KeyError, ZeroDivisionError) as exc:
        return {**row, "status": "fail", "reason": f"unreadable video: {exc}"}

    problems = []
    if decoded.returncode != 0 or decoded.stderr.strip():
        problems.append("full decode error")
    if abs(duration - item["expected_seconds"]) > item.get("duration_tolerance", 0.8):
        problems.append("duration outside tolerance")
    if any(key in item and row[key] != item[key] for key in ("width", "height", "audio")):
        problems.append("resolution or audio track mismatch")
    if "fps" in item and not math.isclose(fps, item["fps"], abs_tol=0.01):
        problems.append("frame rate mismatch")
    if row["bytes"] <= 0:
        problems.append("empty media")
    return {**row, "status": "fail" if problems else "pass", "reason": "; ".join(problems)}


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("usage: audit_media.py FFPROBE_PATH FFMPEG_PATH")
    ffprobe, ffmpeg = sys.argv[1:]
    root = Path.cwd().resolve()
    manifest = json.load(sys.stdin)
    if not isinstance(manifest, list) or not manifest:
        raise ValueError("audit needs a nonempty list of selected media versions")
    report = [audit(root, item, ffprobe=ffprobe, ffmpeg=ffmpeg) for item in manifest]
    writer = csv.DictWriter(sys.stdout, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(report)
    return int(any(row["status"] != "pass" for row in report))


if __name__ == "__main__":
    raise SystemExit(main())
