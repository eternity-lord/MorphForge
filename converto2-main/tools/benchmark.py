"""Measure the real EncodeWorker pipeline on local clips.

Usage (from the project folder, FFmpeg and ffprobe on PATH or beside main.py):

    python tools/benchmark.py --src /path/to/clips --out /path/to/outputs \
        --json results.json [--caps probe|none]

For every .mp4/.mkv/.mov/.avi clip the script runs the same worker code the app
uses (analysis, encode, output verification) and records wall time, encode speed
(media seconds per wall second), output size, the pipeline actually chosen and the
SSIM of the output against the source. SSIM is skipped for interlaced sources
because the reference is not a like-for-like comparison. Nothing is written
outside --out. Clips and outputs are never committed.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.capabilities import probe_capabilities  # noqa: E402
from app.core.ffprobe import probe  # noqa: E402
from app.core.process import tool  # noqa: E402
from app.core.queue import Job  # noqa: E402
from app.core.tv_rules import Options  # noqa: E402
from app.core.worker import EncodeWorker  # noqa: E402

SUFFIXES = {'.mp4', '.mkv', '.mov', '.avi'}


def ssim(reference, candidate, width, height):
    """Mean SSIM of candidate against reference, both scaled to the candidate size."""
    graph = (f'[1:v]scale={width}:{height}:flags=bicubic,setpts=PTS-STARTPTS[ref];'
             f'[0:v]setpts=PTS-STARTPTS[dis];[dis][ref]ssim')
    result = subprocess.run([tool('ffmpeg'), '-hide_banner', '-nostdin', '-i', str(candidate),
                             '-i', str(reference), '-lavfi', graph, '-f', 'null', '-'],
                            capture_output=True, text=True, timeout=1800)
    match = re.search(r'All:([0-9.]+)', result.stderr)
    return float(match.group(1)) if match else None


def run_clip(source, out_dir, caps):
    options = Options(output_mode='Custom', output_folder=str(out_dir), overwrite='Rename')
    job = Job(source, options)
    events = []

    def emit(_identity, changes):
        events.append(changes)

    worker = EncodeWorker(job, options, caps, emit)
    started = time.monotonic()
    worker.run()
    wall = time.monotonic() - started
    final = {}
    for changes in events:
        final.update({k: v for k, v in changes.items() if k in (
            'status', 'reason', 'pipeline', 'encoding_status', 'output', 'size',
            'violations', 'warning')})
    row = {'clip': source.name, 'status': final.get('status'), 'wall_seconds': round(wall, 2),
           'pipeline': final.get('pipeline'), 'encoding_status': final.get('encoding_status', ''),
           'reason': final.get('reason', '')}
    media = job.media or probe(source)
    row['duration_seconds'] = round(media.duration, 3)
    row['source_fps'] = round(float(media.fps), 3)
    row['interlaced'] = bool(media.interlaced)
    row['source_size_mb'] = round(source.stat().st_size / 1e6, 2)
    row['speed_x_realtime'] = round(media.duration / wall, 2) if wall and media.duration else None
    output = final.get('output')
    if output and Path(output).is_file() and final.get('status') in ('TV-Safe ✓', 'Warning', 'Done'):
        out_path = Path(output)
        row['output_size_mb'] = round(out_path.stat().st_size / 1e6, 2)
        row['output_violations'] = final.get('violations', [])
        out_media = probe(out_path)
        row['output_fps'] = round(float(out_media.fps), 3)
        if media.interlaced:
            row['ssim'] = None
        else:
            row['ssim'] = ssim(source, out_path, int(out_media.video['width']),
                               int(out_media.video['height']))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--src', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--caps', choices=('probe', 'none'), default='probe',
                        help='probe: run the real hardware test encodes; none: force CPU')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    caps = probe_capabilities(force=True) if args.caps == 'probe' else {}
    rows = []
    for source in sorted(p for p in args.src.iterdir() if p.suffix.lower() in SUFFIXES):
        print(f'-> {source.name}', flush=True)
        try:
            rows.append(run_clip(source, args.out, caps))
        except Exception as exc:  # a corrupt clip must be reported, not abort the run
            rows.append({'clip': source.name, 'status': 'Error', 'reason': str(exc)[-400:]})
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    summary = {'qsv_device': caps.get('qsv_device'), 'rows': rows}
    if args.json:
        args.json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
