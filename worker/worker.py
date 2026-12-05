import argparse
import json
import os
import subprocess
import sys


def emit_result(status, input_path, output_path, original_size=None,
                compressed_size=None, error=None):
    saved_bytes = None
    saved_percent = None

    if original_size is not None and compressed_size is not None:
        saved_bytes = original_size - compressed_size
        saved_percent = round((saved_bytes / original_size) * 100, 2)

    result = {
        "status": status,
        "input": input_path,
        "output": output_path,
        "originalSizeBytes": original_size,
        "compressedSizeBytes": compressed_size,
        "savedBytes": saved_bytes,
        "savedPercent": saved_percent,
        "compressionApplied": status == "SUCCEEDED",
        "error": error
    }

    print(json.dumps(result))


parser = argparse.ArgumentParser()
parser.add_argument("input")
parser.add_argument("output")
parser.add_argument("--crf", type=int, default=28)
parser.add_argument("--preset", default="medium")
args = parser.parse_args()

if not os.path.isfile(args.input):
    emit_result("FAILED", args.input, args.output, error="Input file not found")
    sys.exit(1)

original_size = os.path.getsize(args.input)

if os.path.exists(args.output):
    os.remove(args.output)

command = [
    "ffmpeg",
    "-y",
    "-i", args.input,
    "-c:v", "libx264",
    "-preset", args.preset,
    "-crf", str(args.crf),
    "-c:a", "aac",
    "-b:a", "128k",
    args.output
]

result = subprocess.run(command)

if result.returncode != 0:
    if os.path.exists(args.output):
        os.remove(args.output)
    emit_result("FAILED", args.input, args.output,
                original_size, error="Compression failed")
    sys.exit(1)

if not os.path.isfile(args.output) or os.path.getsize(args.output) == 0:
    if os.path.exists(args.output):
        os.remove(args.output)
    emit_result("FAILED", args.input, args.output,
                original_size, error="Compression produced no valid output file")
    sys.exit(1)

validation = subprocess.run(
    [
        "ffprobe",
        "-v", "error",
        "-show_entries", "stream=codec_type:format=duration",
        "-of", "json",
        args.output
    ],
    capture_output=True,
    text=True
)

try:
    probe_data = json.loads(validation.stdout)
    duration = float(probe_data["format"]["duration"])
    has_video = any(
        stream.get("codec_type") == "video"
        for stream in probe_data.get("streams", [])
    )
except (ValueError, KeyError, TypeError, json.JSONDecodeError):
    duration = 0
    has_video = False

if validation.returncode != 0 or duration <= 0 or not has_video:
    os.remove(args.output)
    emit_result("FAILED", args.input, args.output,
                original_size, error="Output video validation failed")
    sys.exit(1)

compressed_size = os.path.getsize(args.output)

if compressed_size < original_size:
    emit_result("SUCCEEDED", args.input, args.output,
                original_size, compressed_size)
else:
    os.remove(args.output)
    emit_result("SKIPPED", args.input, args.output,
                original_size, compressed_size,
                error="Compressed output was not smaller than the original")