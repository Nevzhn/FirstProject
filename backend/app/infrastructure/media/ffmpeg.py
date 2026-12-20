"""Local media preparation. Requires ffmpeg and ffprobe on PATH."""
import json
import math
import shutil
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory


from app.domain.errors import InvalidRecording
from app.domain.inspection import PreparedRecording


MAX_DURATION_SECONDS = 3600
MAX_FRAMES = 120
PREPARATION_TIMEOUT_SECONDS = 300
INPUT_OPTIONS = ['-protocol_whitelist', 'file,pipe', '-format_whitelist', 'mov,matroska,webm,wav,mp3,flac,ogg,avi']


def run_tool(args: list[str], deadline: float, *, invalid_input: bool = False) -> str:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('Превышено время подготовки записи')
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=remaining)
    except FileNotFoundError as exc:
        raise RuntimeError(f'Не установлен {args[0]}') from exc
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError('Превышено время подготовки записи') from exc
    if result.returncode:
        if invalid_input:
            raise InvalidRecording('Запись повреждена, не поддерживается или не декодируется')
        raise RuntimeError('Не удалось извлечь материалы записи: ' + result.stderr[-500:])
    return result.stdout


def prepare_recording(path: Path, *, answer: bool = False) -> PreparedRecording:
    path = path.resolve()
    deadline = time.monotonic() + PREPARATION_TIMEOUT_SECONDS
    # Missing storage files may be restored: treat as infrastructure failure.
    if not path.is_file():
        raise FileNotFoundError('Исходная запись отсутствует в хранилище')
    if path.stat().st_size == 0:
        raise InvalidRecording('Запись пуста')
    probe = json.loads(run_tool([
        'ffprobe', '-v', 'error', *INPUT_OPTIONS,
        '-show_entries', 'format=duration,format_name:stream=index,codec_type:stream_disposition=attached_pic',
        '-of', 'json', str(path),
    ], deadline, invalid_input=True))
    try:
        duration = float(probe['format']['duration'])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidRecording('Не удалось определить длительность записи') from exc
    if not math.isfinite(duration) or duration <= 0 or duration > MAX_DURATION_SECONDS:
        raise InvalidRecording('Длительность записи должна быть больше нуля и не превышать 1 час')
    streams = probe.get('streams', [])
    video = next((s for s in streams if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')), None)
    audio = next((s for s in streams if s['codec_type'] == 'audio'), None)
    if answer and video is None:
        raise InvalidRecording('Для ответа требуется видеодорожка')
    if video is None and audio is None:
        raise InvalidRecording('В записи отсутствуют видео и аудио')
    base = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1', *INPUT_OPTIONS]
    mappings = []
    for stream in (video, None if answer else audio):
        if stream is not None:
            mappings += ['-map', f"0:{stream['index']}"]
    # Decode the entire selected streams; probing alone cannot detect truncated packets.
    run_tool([*base, '-i', str(path), *mappings, '-f', 'null', '-'], deadline, invalid_input=True)
    artifacts_root = path.parent.parent / 'artifacts'
    artifacts_root.mkdir(parents=True, exist_ok=True)
    target = artifacts_root / path.name
    prefix = f'artifacts/{path.name}'
    with TemporaryDirectory(prefix=f'.{path.name}-', dir=artifacts_root) as temporary:
        stage = Path(temporary)
        audio_key = None
        if audio is not None and not answer:
            run_tool([*base, '-i', str(path), '-map', f"0:{audio['index']}", '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(stage / 'audio.wav')], deadline)
            audio_key = f'{prefix}/audio.wav'
        frames = []
        if video is not None:
            interval = max(10.0, duration / MAX_FRAMES)
            count = 8 if answer else min(MAX_FRAMES, math.ceil(duration / interval))
            for index in range(count):
                timestamp = index * duration / count if answer else index * interval
                filename = f'frame_{index:04d}.jpg'
                run_tool([*base, '-ss', str(timestamp), '-i', str(path), '-map', f"0:{video['index']}", '-frames:v', '1', '-vf', 'scale=640:-2', '-threads', '1', '-q:v', '3', str(stage / filename)], deadline)
                if not (stage / filename).is_file():
                    if answer:
                        continue  # Short clips may end before the last requested timestamp.
                    raise InvalidRecording('Не удалось извлечь кадр в выбранной точке записи')
                frames.append({'file_key': f'{prefix}/{filename}', 'requested_timestamp_seconds': timestamp})
        metadata = {'duration_seconds': duration, 'has_video': video is not None, 'has_audio': audio is not None, 'audio_file_key': audio_key, 'frames': frames, 'manifest_file_key': f'{prefix}/manifest.json'}
        if answer:
            if not frames:
                raise InvalidRecording('Не удалось извлечь кадры видеоответа')
            metadata['frame_selection_mode'] = 'uniform_answer'
        (stage / 'manifest.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        # Called under the inspection lock; failed attempts never expose partial outputs.
        if target.exists():
            shutil.rmtree(target)
        stage.rename(target)
    return PreparedRecording(duration, metadata)
