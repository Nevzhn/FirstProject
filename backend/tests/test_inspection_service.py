from io import BytesIO
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.application import inspections
from app.infrastructure.storage.local import LocalRecordingStorage


def test_existing_file_is_not_deleted(tmp_path, monkeypatch):
    inspection_id = uuid4()
    monkeypatch.setattr(inspections, 'uuid4', lambda: inspection_id)
    path = tmp_path / str(inspection_id)
    path.write_bytes(b'original')
    create = inspections.CreateInspection(MagicMock(), LocalRecordingStorage(tmp_path))
    with pytest.raises(FileExistsError):
        create(BytesIO(b'new'), 'test.mp4', 100)
    assert path.read_bytes() == b'original'


def test_file_removed_when_commit_fails(tmp_path):
    uow = MagicMock()
    uow.return_value.__enter__.return_value.commit.side_effect = RuntimeError('Database unavailable')
    create = inspections.CreateInspection(uow, LocalRecordingStorage(tmp_path))
    with pytest.raises(RuntimeError, match='Database unavailable'):
        create(BytesIO(b'new'), 'test.mp4', 100)
    assert list(tmp_path.iterdir()) == []
