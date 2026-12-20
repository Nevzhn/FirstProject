from pathlib import Path
from typing import BinaryIO

from app.domain.errors import EmptyRecording, RecordingTooLarge


class LocalRecordingStorage:
    def __init__(self, upload_dir: Path):
        self.upload_dir = upload_dir

    def save(self, key: str, source: BinaryIO, max_bytes: int) -> None:
        path = self.upload_dir / key
        created = False
        try:
            size = 0
            with path.open('xb') as destination:
                created = True
                while chunk := source.read(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise RecordingTooLarge('Превышен допустимый размер файла')
                    destination.write(chunk)
            if not size:
                raise EmptyRecording('Файл не должен быть пустым')
        except Exception:
            if created:
                path.unlink(missing_ok=True)
            raise

    def delete(self, key: str) -> None:
        (self.upload_dir / key).unlink(missing_ok=True)
