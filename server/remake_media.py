"""Bounded, local media processing for the video remake workspace."""
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

MAX_BYTES = 25 * 1024 * 1024
MAX_DURATION = 180
ENCODE = ['-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-threads', '2']
VERTICAL = 'scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24'


def ready():
    if not all(shutil.which(tool) for tool in ('ffmpeg', 'ffprobe')):
        raise ValueError('视频复刻需要在服务器安装 FFmpeg 和 ffprobe')


def run(tool, args, timeout=90, message='无法读取这份媒体，请检查文件格式'):
    ready()
    try:
        return subprocess.run([tool, *map(str, args)], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=timeout, check=True)
    except subprocess.TimeoutExpired as error:
        raise ValueError('媒体处理超时，请剪短视频后重试') from error
    except subprocess.CalledProcessError as error:
        raise ValueError(message) from error


def ff(*args, message='视频处理失败，请检查媒体格式'):
    return run('ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'error', '-y', *args], message=message)


def movie(path, max_duration=MAX_DURATION):
    # Force a single local container. Never let uploads select playlists, external URLs or sidecars.
    meta = json.loads(run('ffprobe', ['-v', 'error', '-protocol_whitelist', 'file', '-f', 'mov',
        '-show_entries', 'stream=codec_type,width,height:format=duration', '-of', 'json', path]).stdout)
    streams = meta.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video'), {})
    duration = float(meta.get('format', {}).get('duration') or 0)
    w, h = video.get('width', 0), video.get('height', 0)
    if not 1 <= duration <= max_duration or not (0 < w <= 8192 and 0 < h <= 8192 and w*h <= 16777216):
        raise ValueError(f'请选择 1–{max_duration} 秒、有有效画面的 MP4 视频')
    return round(duration, 3), any(s.get('codec_type') == 'audio' for s in streams)


def bounded_file(path, limit=MAX_BYTES):
    if not 0 < path.stat().st_size <= limit:
        raise ValueError('视频文件超出存储上限，请缩短原片或降低码率')
    return path.read_bytes()


def prepare_source(folder, raw):
    source = folder / 'source.mp4'
    source.write_bytes(raw)
    duration, audio = movie(source)
    playable = folder / 'original.mp4'
    ff('-protocol_whitelist', 'file', '-f', 'mov', '-i', source, '-map', '0:v:0', '-map', '0:a:0?',
       '-t', str(duration), '-vf', "scale=w='min(720,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1,fps=24",
       *ENCODE, '-crf', '25', '-maxrate', '1500k', '-bufsize', '3000k', '-c:a', 'aac', '-b:a', '80k',
       '-movflags', '+faststart', playable)
    return playable, duration, audio


def speech_track(folder, path):
    target = folder / 'speech.mp3'
    ff('-i', path, '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', '-b:a', '40k', target)
    return target.read_bytes()


def ranges(path, duration):
    analysis = run('ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'info', '-i', path, '-an',
        '-vf', "fps=4,scale=160:-2,select='gt(scene,0.22)',showinfo", '-f', 'null', '-'])
    cuts = [float(t) for t in re.findall(r'pts_time:([0-9.]+)', analysis.stderr.decode(errors='replace'))]
    # Keep actual cuts when possible, and cover long takes with evenly spaced viewpoints.
    target = min(6, max(1, round(duration / 7), min(len(cuts) + 1, round(duration / 3))))
    bounds = [0.]
    for i in range(1, target):
        ideal, step = duration*i/target, duration/target
        nearby = [c for c in cuts if abs(c-ideal) < step*.45 and c > bounds[-1]+1 and c < duration-1]
        bounds.append(min(nearby, key=lambda c: abs(c-ideal)) if nearby else round(ideal, 3))
    return list(zip(bounds, bounds[1:] + [duration]))


def samples(folder, source, index, start, end):
    frames = []
    for j, fraction in enumerate((.16, .5, .84)):
        path = folder / f'frame-{index}-{j}.jpg'
        at = round(start + (end-start)*fraction, 3)
        ff('-ss', str(at), '-i', source, '-frames:v', '1', '-vf', 'scale=480:720:force_original_aspect_ratio=decrease',
           '-q:v', '3', path)
        frames.append((at, path))
    sheet = folder / f'sheet-{index}.jpg'
    ff('-i', frames[0][1], '-i', frames[1][1], '-i', frames[2][1], '-filter_complex', 'hstack=inputs=3',
       '-frames:v', '1', '-q:v', '4', sheet)
    return frames, sheet.read_bytes()


def motion_clip(folder, source, start, end):
    """A silent visual reference within the video model's single-clip duration window."""
    length = end - start
    seconds = max(2.1, min(14.8, length))
    target = folder / 'movement.mp4'
    ff('-ss', str(start), '-t', str(length), '-i', source, '-map', '0:v:0', '-an',
       '-vf', f'setpts={seconds / length:.8f}*(PTS-STARTPTS),fps=24,'
       'scale=480:854:force_original_aspect_ratio=decrease,pad=480:854:(ow-iw)/2:(oh-ih)/2,setsar=1,tpad=stop_mode=clone:stop_duration=0.2',
       '-t', str(seconds), *ENCODE, '-crf', '24', '-maxrate', '650k', '-bufsize', '1300k', '-movflags', '+faststart', target)
    return bounded_file(target, 3*1024*1024)


def photo(folder, raw, name):
    if raw.startswith(b'\xff\xd8\xff'):
        fmt = 'mjpeg'
    elif raw.startswith(b'\x89PNG\r\n\x1a\n'):
        fmt = 'png_pipe'
    elif raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
        fmt = 'webp_pipe'
    else:
        raise ValueError('人物或关键帧需要有效的 JPG、PNG 或 WebP 图片')
    src, dst = folder / (name + '.input'), folder / (name + '.jpg')
    src.write_bytes(raw)
    ff('-max_alloc', '67108864', '-protocol_whitelist', 'file', '-f', fmt, '-i', src, '-frames:v', '1',
       '-vf', 'scale=720:1280:force_original_aspect_ratio=decrease', '-q:v', '3', dst)
    return bounded_file(dst, 2*1024*1024)


def voice_sample(folder, raw, fmt):
    src, dst = folder / 'voice.input', folder / 'voice.wav'
    src.write_bytes(raw)
    duration = run('ffprobe', ['-v', 'error', '-protocol_whitelist', 'file', '-f', fmt,
        '-show_entries', 'format=duration', '-of', 'default=nk=1:nw=1', src]).stdout
    if not 2 <= float(duration) <= 15:
        raise ValueError('人物声音样本需要 2–15 秒')
    ff('-protocol_whitelist', 'file', '-f', fmt, '-i', src, '-vn', '-ac', '1', '-ar', '24000',
       '-c:a', 'pcm_s16le', '-t', '15', dst)
    return bounded_file(dst, 1024*1024)


def demo_frame(folder, source_frame, portrait, garment=None):
    refs = [r for r in (source_frame, portrait, garment) if r]
    if len(refs) == 1:
        return source_frame
    # Keep composite reference sheets visibly distinct from a model-generated try-on.
    inputs, filters = [], []
    height = 960 // len(refs)
    for i, raw in enumerate(refs):
        image = folder / f'demo-input-{i}.jpg'
        image.write_bytes(raw)
        inputs.extend(['-i', image])
        fit = (f'scale=540:{height}:force_original_aspect_ratio=decrease,pad=540:{height}:(ow-iw)/2:(oh-ih)/2'
               if garment and i == len(refs)-1 else f'scale=540:{height}:force_original_aspect_ratio=increase,crop=540:{height}')
        filters.append(f'[{i}:v]{fit},setsar=1[p{i}]')
    filters.append(''.join(f'[p{i}]' for i in range(len(refs)))+f'vstack=inputs={len(refs)}')
    out = folder / 'demo-board.jpg'
    ff(*inputs, '-filter_complex', ';'.join(filters), '-frames:v', '1', '-q:v', '3', out)
    return out.read_bytes()


def demo_clip(folder, frame, seconds, index):
    jpg = folder / f'board-{index}.jpg'
    mp4 = folder / f'proof-{index}.mp4'
    jpg.write_bytes(frame)
    ff('-loop', '1', '-framerate', '24', '-i', jpg, '-t', str(seconds), '-vf',
       "scale=540:960:force_original_aspect_ratio=decrease,pad=540:960:(ow-iw)/2:(oh-ih)/2,setsar=1",
       *ENCODE, '-an', mp4)
    return mp4.read_bytes()


def assemble(folder, clips, seconds, sound):
    names = []
    for i, (blob, length) in enumerate(zip(clips, seconds)):
        src, dst = folder / f'raw-{i}.mp4', folder / f'cut-{i}.mp4'
        src.write_bytes(blob)
        duration, has_audio = movie(src, max_duration=30)
        if duration < length - .4:
            raise ValueError(f'第 {i+1} 镜返回的视频过短，请重新生成该镜头')
        if sound and not has_audio:
            raise ValueError(f'第 {i+1} 镜缺少要求的音轨，请检查视频模型')
        audio = ['-map', '0:a:0', '-af', 'apad', '-c:a', 'aac', '-ar', '48000', '-ac', '2'] if sound else ['-an']
        ff('-protocol_whitelist', 'file', '-f', 'mov', '-i', src, '-map', '0:v:0', '-t', str(length), '-vf',
           VERTICAL + ',tpad=stop_mode=clone:stop_duration=0.4', *ENCODE, '-crf', '22',
           '-maxrate', '2200k', '-bufsize', '4400k', *audio, dst)
        names.append("file '" + dst.name + "'")
    listing = folder / 'cuts.txt'
    listing.write_text('\n'.join(names))
    out = folder / 'final.mp4'
    ff('-f', 'concat', '-safe', '1', '-protocol_whitelist', 'file', '-i', listing, '-c', 'copy',
       '-movflags', '+faststart', out)
    actual, has_audio = movie(out, max_duration=MAX_DURATION)
    if not math.isclose(actual, sum(seconds), abs_tol=.5) or sound != has_audio:
        raise ValueError('成片时长或音轨校验失败')
    return bounded_file(out, 40*1024*1024)
