"""Round 3: capability-gated field order, readable fallback reasons and remux policy."""
import shutil
from fractions import Fraction
from pathlib import Path

import pytest

from app.core.capabilities import summarize_error, _top_option_supported
from app.core.ffprobe import Media, Cadence, rate
from app.core.pipeline import build_command
from app.core.tv_rules import Options


def interlaced(field_order='tt'):
    video = dict(codec_type='video', codec_name='h264', width=720, height=576, pix_fmt='yuv420p',
                 r_frame_rate='25/1', avg_frame_rate='25/1', duration='2', nb_frames='50',
                 field_order=field_order, sample_aspect_ratio='1:1')
    return Media(Path('clip فارسی.mp4'), [video, dict(codec_type='audio', codec_name='aac',
                 profile='LC', sample_rate='48000', channels=2, duration='2')],
                 {'duration': '2'}, Cadence(rate('25'), samples=49))


def keep_options():
    return Options(deinterlace=False, method='Drop / Duplicate')


def test_summarize_error_keeps_one_readable_line_per_cause():
    raw = ('[QSV @ 0x55a708be5100] No supported child device type is enabled\n'
           'Device creation failed: -38.\n'
           "Failed to set value 'qsv=hw' for option 'init_hw_device': Function not implemented\n"
           '[QSV @ 0x55a708be5101] No supported child device type is enabled\n')
    text = summarize_error(raw)
    assert text == 'No supported child device type is enabled; Device creation failed: -38.'
    assert '0x55a7' not in text and len(text) <= 200


def test_summarize_error_empty_has_fallback_text():
    assert summarize_error('') == 'test encode failed'


def test_top_flag_is_emitted_when_probe_accepts_it():
    plan = build_command(interlaced('tt'), keep_options(), Path('o.mp4'),
                         {'top_option': True}, software=True, executable='ffmpeg')
    assert plan.command[plan.command.index('-top') + 1] == '1'
    assert 'WARNING' not in plan.encoding_status


def test_top_flag_is_omitted_and_user_warned_for_bottom_first_source():
    plan = build_command(interlaced('bb'), keep_options(), Path('o.mp4'),
                         {'top_option': False}, software=True, executable='ffmpeg')
    assert '-top' not in plan.command
    assert 'cannot signal bottom-field-first' in plan.encoding_status


def test_top_flag_omitted_for_top_first_source_without_warning():
    plan = build_command(interlaced('tt'), keep_options(), Path('o.mp4'),
                         {'top_option': False}, software=True, executable='ffmpeg')
    assert '-top' not in plan.command
    assert 'WARNING' not in plan.encoding_status


def test_real_top_probe_matches_what_ffmpeg_accepts(tmp_path):
    if not (shutil.which('ffmpeg') and shutil.which('ffprobe')):
        pytest.skip('FFmpeg and ffprobe required')
    import subprocess
    sample = tmp_path / 'direct.mp4'
    direct = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i',
                             'color=size=320x240:rate=25', '-t', '0.2', '-c:v', 'libx264',
                             '-flags', '+ilme+ildct', '-top', '1', '-pix_fmt', 'yuv420p', str(sample)],
                            capture_output=True, text=True)
    assert _top_option_supported('ffmpeg') == (direct.returncode == 0)
