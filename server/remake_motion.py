"""Measure matched intervals in the normalized reference and the finished edit."""
import json
import os
from pathlib import Path
import subprocess
import sys

HELPER = Path(__file__).parent / 'resources' / 'openmotion' / 'measure_motion.py'
LOCAL_PYTHON = Path(__file__).resolve().parents[1] / '.venv-motion' / 'bin' / 'python'


def window(start, end, source_length):
    # Use the same relative phase even if an editor changes the finished shot length.
    half = min(.30, 1.2 / source_length)
    return {'start': round(start + (end-start) * (.5-half), 4),
            'end': round(start + (end-start) * (.5+half), 4)}


def measure(path, windows):
    """Keep analysis/render usable on installations without the optional vision runtime."""
    python = os.getenv('DAOLOOK_MOTION_PYTHON') or (str(LOCAL_PYTHON) if LOCAL_PYTHON.is_file() else sys.executable)
    env = {**os.environ, 'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1', 'OPENCV_FFMPEG_THREADS': '2'}
    try:
        result = subprocess.run([python, '-I', str(HELPER), str(path)], input=json.dumps(windows),
                                capture_output=True, text=True, env=env, timeout=60, check=True)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return [{'start': w['start'], 'end': w['end'], 'status': 'unavailable'} for w in windows]


def observe(source, edges):
    return measure(source, [window(start, end, end-start) for start, end in edges])


def compare(final, shots):
    windows = []
    at = 0
    for shot in shots:
        source = shot['source_motion']
        scale = shot['seconds'] / (shot['end'] - shot['start'])
        windows.append({'start': round(at + (source['start']-shot['start'])*scale, 4),
                        'end': round(at + (source['end']-shot['start'])*scale, 4), 'reference': source})
        at += shot['seconds']
    return measure(final, windows)


def description(result):
    if not result:
        return '尚无运动测量记录'
    if result['status'] == 'unavailable':
        return '本次未取得本地运动测量'
    if result['status'] != 'measured':
        return '这段画面无法持续跟踪足够的特征点'
    return (f"在 {result['start']:g}–{result['end']:g} 秒，整体特征位移幅度约 "
            f"{result['spanPercent']:g}%（按画幅归一化）")
