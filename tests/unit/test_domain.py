import ast
from pathlib import Path

import pytest

from app.domain.inspection import Inspection, InspectionStatus, ProcessingResult


def inspection():
    return Inspection(id='id', file_key='key', original_filename='video.mp4')


def test_retries_stop_at_limit():
    item = inspection()
    for _ in range(3):
        assert item.start(3)
        item.fail('temporary', 3)
    assert item.attempts == 3
    assert item.status == InspectionStatus.FAILED
    assert not item.start(3)


def test_permanent_failure_and_interrupted_last_attempt():
    item = inspection()
    item.start(3)
    item.fail('invalid', 3, permanent=True)
    assert item.status == InspectionStatus.FAILED
    interrupted = inspection()
    interrupted.attempts = 3
    interrupted.status = InspectionStatus.PROCESSING
    assert not interrupted.start(3)
    assert interrupted.status == InspectionStatus.FAILED


def test_completion_requires_processing_and_is_terminal():
    item = inspection()
    with pytest.raises(ValueError):
        item.complete(ProcessingResult('result'))
    item.start(3)
    item.complete(ProcessingResult('result', duration_seconds=10))
    assert item.duration_seconds == 10
    assert item.terminal
    assert not item.start(3)


def test_domain_and_application_have_no_infrastructure_imports():
    root = Path(__file__).resolve().parents[2] / 'backend/app'
    for layer in ('domain', 'application'):
        for path in (root / layer).glob('*.py'):
            for node in ast.walk(ast.parse(path.read_text())):
                modules = [node.module or ''] if isinstance(node, ast.ImportFrom) else [n.name for n in node.names] if isinstance(node, ast.Import) else []
                for module in modules:
                    assert not module.startswith(('sqlalchemy', 'fastapi', 'httpx', 'pika', 'app.infrastructure', 'app.presentation', 'app.bootstrap')), (path, module)
                    if layer == 'domain':
                        assert not module.startswith('app.application'), (path, module)
