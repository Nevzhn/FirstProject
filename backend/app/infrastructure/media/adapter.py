import json
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from app.domain.frame_selection import FrameSelection
from app.domain.inspection import PreparedRecording
from app.domain.errors import InvalidRecording
from app.infrastructure.media import ffmpeg


class FFmpegMediaPreparer:
    def __init__(self, upload_dir: Path):
        self.upload_dir = upload_dir

    def prepare(self, file_key: str):
        return ffmpeg.prepare_recording(self.upload_dir / file_key)

    def prepare_answer(self, file_key: str):
        return ffmpeg.prepare_recording(self.upload_dir / file_key, answer=True)

    def select_frames(self, file_key: str, prepared: PreparedRecording, selection: FrameSelection):
        root = self.upload_dir.parent
        metadata = dict(prepared.metadata)
        overview = {frame['requested_timestamp_seconds']: frame for frame in metadata['frames']}
        wanted = set(selection.timestamps)
        remaining = sorted(set(overview) - wanted)
        spare = max(0, selection.max_frames - len(wanted))
        if len(remaining) > spare:
            remaining = ([remaining[round(i * (len(remaining) - 1) / (spare - 1))] for i in range(spare)]
                         if spare > 1 else remaining[:spare])
        wanted.update(remaining)
        target = root / 'artifacts' / file_key
        missing = sorted(wanted - set(overview))
        deadline = time.monotonic() + ffmpeg.PREPARATION_TIMEOUT_SECONDS
        extracted = {}
        if missing:
            with TemporaryDirectory(prefix='.keywords-', dir=target) as temporary:
                stage = Path(temporary)
                for index, timestamp in enumerate(missing):
                    filename = f'frame_{index:04d}.jpg'
                    ffmpeg.run_tool([
                        'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
                        *ffmpeg.INPUT_OPTIONS, '-ss', str(timestamp), '-i', str((self.upload_dir / file_key).resolve()),
                        '-map', '0:V:0', '-frames:v', '1', '-vf', 'scale=640:-2', '-threads', '1', '-q:v', '3', str(stage / filename),
                    ], deadline)
                    if not (stage / filename).is_file():
                        raise InvalidRecording('Не удалось извлечь кадр вокруг ключевого слова')
                    extracted[timestamp] = {'file_key': f'artifacts/{file_key}/keyword_frames/{filename}',
                                            'requested_timestamp_seconds': timestamp}
                destination = target / 'keyword_frames'
                if destination.exists():
                    shutil.rmtree(destination)
                stage.rename(destination)
        frames = {**overview, **extracted}
        metadata['frames'] = [frames[t] for t in sorted(wanted)]
        metadata['keyword_events'] = selection.events
        metadata['frame_selection_mode'] = ('keywords_and_overview' if selection.events else
                                            'overview_no_keywords' if selection.words_available else 'overview_word_timestamps_missing')
        metadata['frame_budget_limited'] = selection.limited or len(set(overview) | set(selection.timestamps)) > selection.max_frames
        manifest = root / metadata['manifest_file_key']
        temporary_manifest = manifest.with_suffix('.tmp')
        temporary_manifest.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary_manifest.replace(manifest)
        return PreparedRecording(prepared.duration_seconds, metadata)
