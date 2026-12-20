"""Composition root: connects application ports to concrete adapters."""
from pathlib import Path

from app.core.config import get_frame_keywords, get_frame_window_seconds, get_frame_budget
from app.domain.errors import UnknownInspection
from app.domain.frame_selection import KeywordFramePolicy
from app.application.inspections import CreateInspection, InspectionQueries
from app.application.recordings import SubmitRecording, ProcessRecording
from app.application.processing import AnalyzeRecording, ProcessInspection
from app.infrastructure.vision.adapter import QwenFrameAnalyzer
from app.infrastructure.asr.adapter import GigaAMSpeechRecognizer
from app.infrastructure.database.uow import SqlAlchemyUnitOfWorkFactory
from app.infrastructure.media.adapter import FFmpegMediaPreparer
from app.infrastructure.storage.local import LocalRecordingStorage


def build_create_inspection(engine, upload_dir: Path) -> CreateInspection:
    return CreateInspection(SqlAlchemyUnitOfWorkFactory(engine), LocalRecordingStorage(upload_dir))


def build_submit_recording(engine, upload_dir):
    return SubmitRecording(SqlAlchemyUnitOfWorkFactory(engine), LocalRecordingStorage(upload_dir))


def build_queries(engine) -> InspectionQueries:
    return InspectionQueries(SqlAlchemyUnitOfWorkFactory(engine))


def build_process_inspection(engine, upload_dir: Path):
    pipeline = AnalyzeRecording(FFmpegMediaPreparer(upload_dir), GigaAMSpeechRecognizer(upload_dir.parent), QwenFrameAnalyzer(upload_dir.parent),
                                KeywordFramePolicy(get_frame_keywords(), get_frame_window_seconds(), get_frame_budget()))
    from app.application.checklist import BuildChecklist
    from app.infrastructure.vision.checklist import QwenChecklistWriter
    process = ProcessInspection(SqlAlchemyUnitOfWorkFactory(engine), pipeline,
                                BuildChecklist(build_documentation_index(), QwenChecklistWriter()))
    followups = build_followups(engine, upload_dir)
    uow = SqlAlchemyUnitOfWorkFactory(engine)
    material = ProcessRecording(uow, FFmpegMediaPreparer(upload_dir).prepare_answer, followups)

    def run(inspection_id, recording_id=None):
        if recording_id:
            with uow() as unit:
                row = unit.recordings.get(recording_id)
                if not row or row.inspection_id != inspection_id:
                    raise UnknownInspection('Запись не найдена в этом испытании')
            return material(recording_id)
        # A message already published before migration may contain only the old material UUID.
        with uow() as unit:
            row = unit.recordings.get(inspection_id)
        if row and row.followup_id:
            return material(inspection_id)
        process(inspection_id)
        followups.ensure_for_inspection(inspection_id)
    return run


def build_documentation_index():
    from app.core.config import get_qdrant_url, get_document_collection, get_embedding_cache
    from app.infrastructure.retrieval.e5 import E5Embeddings
    from app.infrastructure.retrieval.qdrant import QdrantDocumentationIndex
    return QdrantDocumentationIndex(get_qdrant_url(), get_document_collection(), E5Embeddings(get_embedding_cache()))


def build_followups(engine, upload_dir=None):
    from app.application.followups import Followups
    if upload_dir is None:
        return Followups(SqlAlchemyUnitOfWorkFactory(engine))
    from app.application.followup_graph import build_followup_graph
    from app.infrastructure.vision.followup_decision import QwenFollowupDecisionMaker
    graph = build_followup_graph(QwenFrameAnalyzer(upload_dir.parent), QwenFollowupDecisionMaker())
    return Followups(SqlAlchemyUnitOfWorkFactory(engine), graph)


def build_task_answers(engine):
    from app.application.task_answers import TaskAnswers
    return TaskAnswers(SqlAlchemyUnitOfWorkFactory(engine))
