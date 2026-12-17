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


# ---- Stream copy (remux) gate: real FFmpeg, skipped when FFmpeg is absent -------------
import subprocess  # noqa: E402

from app.core.ffprobe import probe  # noqa: E402
from app.core.queue import Job  # noqa: E402
from app.core.worker import EncodeWorker  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')),
                                  reason='FFmpeg and ffprobe required')


def _make_clip(path, rate='60000/1001', size='1920x1080', seconds='2', colour=True, interlace=False):
    command = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i',
               f'testsrc2=size={size}:rate={rate}', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
               '-t', seconds]
    if interlace:
        command += ['-vf', 'tinterlace=mode=interleave_top,setfield=tff', '-flags', '+ilme+ildct']
    command += ['-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                '-b:v', '4M']
    if colour:
        # Same VUI rewrite the app applies to its own output (libx264 alone omits transfer/primaries).
        command += ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
                    '-color_range', 'tv', '-bsf:v',
                    'h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0']
    command += ['-c:a', 'aac', '-b:a', '128k', str(path)]
    subprocess.run(command, check=True)
    return path


def _run_worker(source, out_dir, caps=None):
    options = Options(output_mode='Custom', output_folder=str(out_dir), overwrite='Rename')
    job = Job(source, options)
    events = []
    worker = EncodeWorker(job, options, caps or {}, lambda _id, changes: events.append(changes))
    worker.run()
    final = {}
    for changes in events:
        final.update(changes)
    return final


@needs_ffmpeg
def test_compliant_1080p5994_is_stream_copied_and_verified(tmp_path):
    source = _make_clip(tmp_path / 'compliant 1080p5994 نمونه.mp4')
    final = _run_worker(source, tmp_path / 'out')
    assert final['pipeline'] == 'Stream copy'
    assert final['status'] == 'TV-Safe ✓'
    assert final.get('violations') == []
    output = probe(final['output'])
    assert output.video['codec_name'] == 'h264' and output.video['codec_tag_string'] == 'avc1'
    assert output.video['r_frame_rate'] == '60000/1001' and output.video['avg_frame_rate'] == '60000/1001'
    assert abs(float(output.video['duration']) - float(probe(source).video['duration'])) < .04
    from app.core.tv_rules import faststart_ok
    assert faststart_ok(final['output'])


@needs_ffmpeg
def test_missing_colour_tags_fall_back_to_encoder(tmp_path):
    source = _make_clip(tmp_path / 'uncoloured.mp4', size='1280x720', rate='25', colour=False)
    final = _run_worker(source, tmp_path / 'out')
    assert final['pipeline'] != 'Stream copy'
    assert final['status'] in ('TV-Safe ✓', 'Warning')


@needs_ffmpeg
def test_interlaced_source_is_never_stream_copied(tmp_path):
    source = _make_clip(tmp_path / 'interlaced.mp4', size='720x576', rate='25', interlace=True)
    final = _run_worker(source, tmp_path / 'out')
    assert final['pipeline'] != 'Stream copy'


def test_stream_copy_plan_rejects_resize_and_interlace():
    from app.core.worker import EncodeWorker as Worker
    worker = Worker.__new__(Worker)  # plan policy is pure; no job or process is needed
    big = Media(Path('x.mp4'), [dict(codec_type='video', codec_name='h264', pix_fmt='yuv420p', profile='High',
                codec_tag_string='avc1', level=42, width=3840, height=2160, r_frame_rate='25/1', avg_frame_rate='25/1',
                duration='2', field_order='progressive', sample_aspect_ratio='1:1', color_space='bt709',
                color_transfer='bt709', color_primaries='bt709', color_range='tv', start_time='0')],
                {'duration': '2'}, Cadence(rate('25'), samples=49))
    assert worker._stream_copy_plan(big, Options(), Path('o.mp4')) is None  # 4K is scaled to the 1080p preset
    inter = interlaced('tt')
    assert worker._stream_copy_plan(inter, Options(), Path('o.mp4')) is None


@needs_ffmpeg
def test_alt_encoder_detection_reports_real_result(tmp_path):
    import subprocess as sp
    from app.core.capabilities import _probe_alt_encoder, ALT_ENCODERS
    listed = sp.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True).stdout
    for codec in ALT_ENCODERS:
        result = _probe_alt_encoder('ffmpeg', listed, codec)
        assert set(result) == {'available', 'reason'}
        assert result['available'] is bool(result['available'])
        if not result['available']:
            assert result['reason']
    assert _probe_alt_encoder('ffmpeg', listed, 'h264_nonexistent') == {
        'available': False, 'reason': 'FFmpeg lacks h264_nonexistent'}
