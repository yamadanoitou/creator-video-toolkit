#!/usr/bin/env python3
"""Local recording tools: SRT generation, silence cutting, and filler cleanup."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
FILLERS_JA = (
    "えっと",
    "えーっと",
    "えー",
    "ええと",
    "あの",
    "その",
    "まあ",
    "まー",
)


def format_timestamp(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    if millis == 1000:
        secs += 1
        millis = 0
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def resolve_binary(name: str, override: str | None = None) -> str:
    if override:
        return override
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} was not found on PATH. Install ffmpeg or pass --ffmpeg/--ffprobe.")
    return found


def clean_fillers(text: str, fillers: tuple[str, ...] = FILLERS_JA) -> str:
    cleaned = text
    for filler in sorted(fillers, key=len, reverse=True):
        cleaned = re.sub(rf"(?<![\w]){re.escape(filler)}[、,\s]*", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"^[、,\s]+", "", cleaned)
    return cleaned


def clean_srt_text(srt_text: str) -> str:
    out_lines: list[str] = []
    for line in srt_text.splitlines():
        if re.match(r"^\d+$", line) or "-->" in line or not line.strip():
            out_lines.append(line)
        else:
            out_lines.append(clean_fillers(line))
    return "\n".join(out_lines).rstrip() + "\n"


def transcribe_to_srt(
    input_path: Path,
    output_path: Path,
    model_size: str,
    device: str,
    compute_type: str,
    clean: bool,
) -> None:
    from faster_whisper import WhisperModel

    if not input_path.exists():
        raise FileNotFoundError(input_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments, info = model.transcribe(
        str(input_path),
        language="ja",
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )
    print(f"language={info.language} probability={info.language_probability:.1%}")

    lines: list[str] = []
    count = 0
    for count, segment in enumerate(segments, start=1):
        text = segment.text.strip()
        if clean:
            text = clean_fillers(text)
        lines.append(
            f"{count}\n"
            f"{format_timestamp(segment.start)} --> {format_timestamp(segment.end)}\n"
            f"{text}\n"
        )
        print(f"[{format_timestamp(segment.start)}] {text}")

    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {output_path} ({count} segments)")


def media_duration(input_path: Path, ffprobe: str) -> float:
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(input_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(json.loads(result.stdout)["format"]["duration"])


def detect_silence(
    input_path: Path,
    threshold_sec: float,
    noise_db: int,
    ffmpeg: str,
    ffprobe: str,
) -> tuple[list[dict[str, float]], float]:
    total_duration = media_duration(input_path, ffprobe)
    result = subprocess.run(
        [
            ffmpeg,
            "-i",
            str(input_path),
            "-af",
            f"silencedetect=noise={noise_db}dB:d={threshold_sec}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )

    silences: list[dict[str, float]] = []
    current: dict[str, float] = {}
    for line in result.stderr.splitlines():
        if "silence_start:" in line:
            current = {"start": float(line.split("silence_start:", 1)[1].strip().split()[0])}
        elif "silence_end:" in line:
            end = float(line.split("silence_end:", 1)[1].strip().split()[0])
            if "start" in current:
                current["end"] = end
                silences.append(current)
            current = {}
    if current and "start" in current:
        current["end"] = total_duration
        silences.append(current)
    return silences, total_duration


def build_voice_segments(
    silences: list[dict[str, float]],
    total_duration: float,
    padding: float = 0.05,
) -> list[dict[str, float]]:
    segments: list[dict[str, float]] = []
    previous_end = 0.0
    for silence in silences:
        if silence["start"] > previous_end:
            segments.append(
                {
                    "start": max(0.0, previous_end - padding),
                    "end": min(total_duration, silence["start"] + padding),
                }
            )
        previous_end = silence["end"]
    if previous_end < total_duration:
        segments.append({"start": max(0.0, previous_end - padding), "end": total_duration})
    return [seg for seg in segments if seg["end"] > seg["start"]]


def cut_and_concat(input_path: Path, segments: list[dict[str, float]], output_path: Path, ffmpeg: str) -> None:
    if not segments:
        raise RuntimeError("No voice segments were detected.")
    if input_path.suffix.lower() not in VIDEO_EXTS:
        raise RuntimeError("cut-silence currently supports video files with audio tracks.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for idx, seg in enumerate(segments):
        filter_parts.append(
            f"[0:v]trim=start={seg['start']}:end={seg['end']},setpts=PTS-STARTPTS[v{idx}];"
            f"[0:a]atrim=start={seg['start']}:end={seg['end']},asetpts=PTS-STARTPTS[a{idx}];"
        )
        concat_inputs.append(f"[v{idx}][a{idx}]")
    filter_complex = "".join(filter_parts) + "".join(concat_inputs)
    filter_complex += f"concat=n={len(segments)}:v=1:a=1[outv][outa]"

    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(input_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[outv]",
            "-map",
            "[outa]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(output_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def command_transcribe(args: argparse.Namespace) -> int:
    device = args.device
    compute_type = args.compute_type or "default"
    transcribe_to_srt(
        Path(args.input),
        Path(args.output),
        args.model,
        device,
        compute_type,
        args.clean_fillers,
    )
    return 0


def command_cut_silence(args: argparse.Namespace) -> int:
    ffmpeg = resolve_binary("ffmpeg", args.ffmpeg)
    ffprobe = resolve_binary("ffprobe", args.ffprobe)
    input_path = Path(args.input)
    output_path = Path(args.output)
    silences, total_duration = detect_silence(input_path, args.threshold, args.noise_db, ffmpeg, ffprobe)
    segments = build_voice_segments(silences, total_duration, args.padding)
    kept = sum(seg["end"] - seg["start"] for seg in segments)
    print(f"duration={total_duration:.1f}s silences={len(silences)} segments={len(segments)} kept={kept:.1f}s")
    cut_and_concat(input_path, segments, output_path, ffmpeg)
    print(f"wrote {output_path}")
    return 0


def command_clean_srt(args: argparse.Namespace) -> int:
    source = Path(args.input)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(clean_srt_text(source.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"wrote {output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local creator recording toolkit.")
    sub = parser.add_subparsers(dest="command", required=True)

    transcribe = sub.add_parser("transcribe", help="Generate SRT subtitles with faster-whisper.")
    transcribe.add_argument("input", help="Input video or audio file")
    transcribe.add_argument("--output", "-o", required=True, help="Output SRT path")
    transcribe.add_argument("--model", default="large-v3", help="Whisper model size")
    transcribe.add_argument("--device", default="auto", help="auto, cuda, or cpu")
    transcribe.add_argument("--compute-type", default=None, help="faster-whisper compute type")
    transcribe.add_argument("--clean-fillers", action="store_true", help="Clean common Japanese fillers")
    transcribe.set_defaults(func=command_transcribe)

    cut = sub.add_parser("cut-silence", help="Remove long silent sections from a video.")
    cut.add_argument("input", help="Input video file")
    cut.add_argument("--output", "-o", required=True, help="Output video path")
    cut.add_argument("--threshold", "-t", type=float, default=0.8, help="Minimum silence duration in seconds")
    cut.add_argument("--noise-db", type=int, default=-35, help="Silence threshold in dB")
    cut.add_argument("--padding", type=float, default=0.05, help="Padding around kept voice segments")
    cut.add_argument("--ffmpeg", help="ffmpeg binary path")
    cut.add_argument("--ffprobe", help="ffprobe binary path")
    cut.set_defaults(func=command_cut_silence)

    clean = sub.add_parser("clean-srt", help="Clean filler words from an existing SRT file.")
    clean.add_argument("input", help="Input SRT path")
    clean.add_argument("--output", "-o", required=True, help="Output SRT path")
    clean.set_defaults(func=command_clean_srt)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
