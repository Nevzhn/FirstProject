from fastapi.responses import FileResponse
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import AwareDatetime

from app.domain.errors import EmptyRecording, RecordingTooLarge, UnknownInspection, ChecklistNotReady
from app.presentation.api.schemas import ChecklistRead, ChecklistSummaryRead, InspectionCreate, InspectionRead, RecordingRead, InspectionListItem

router = APIRouter(prefix='/inspections', tags=['inspections'])


@router.post('', response_model=InspectionRead, status_code=202)
def create_inspection(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File()],
    performed_at: Annotated[AwareDatetime | None, Form()] = None,
    duration_seconds: Annotated[float | None, Form(gt=0, allow_inf_nan=False)] = None,
    documentation_profile: Annotated[Literal["DEMO-HINGE-01@1.0"] | None, Form()] = None,
):
    metadata = InspectionCreate(performed_at=performed_at, duration_seconds=duration_seconds, documentation_profile=documentation_profile)
    try:
        inspection = request.app.state.create_inspection(
            source=file.file,
            original_filename=file.filename,
            max_upload_bytes=request.app.state.max_upload_bytes,
            performed_at=metadata.performed_at,
            duration_seconds=metadata.duration_seconds,
            documentation_profile=metadata.documentation_profile,
        )
    except EmptyRecording as exc:
        raise HTTPException(422, str(exc)) from exc
    except RecordingTooLarge as exc:
        raise HTTPException(413, str(exc)) from exc
    finally:
        file.file.close()
    response.headers['Location'] = f'/inspections/{inspection.id}'
    return request.app.state.inspection_queries.public_views([inspection])[0]


@router.get('', response_model=list[InspectionListItem])
def list_inspections(request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 20,
                     offset: Annotated[int, Query(ge=0)] = 0):
    queries = request.app.state.inspection_queries
    return queries.public_views(queries.list(limit, offset))


@router.get('/{inspection_id}', response_model=InspectionRead)
def get_inspection(inspection_id: UUID, request: Request):
    try:
        queries = request.app.state.inspection_queries
        return queries.public_views([queries.get(str(inspection_id))])[0]
    except UnknownInspection as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get('/{inspection_id}/checklist', response_model=ChecklistRead)
def get_checklist(inspection_id: UUID, request: Request):
    try:
        queries = request.app.state.inspection_queries
        checklist = queries.checklist(str(inspection_id))
        return {**vars(checklist), 'inspection': queries.public_views([checklist.inspection])[0]}
    except UnknownInspection as exc:
        raise HTTPException(404, str(exc)) from exc
    except ChecklistNotReady as exc:
        raise HTTPException(409, {'message': str(exc), 'status': exc.status}) from exc


@router.get('/{inspection_id}/checklist/summary', response_model=ChecklistSummaryRead,
            summary='Короткий итог и задания без технических подробностей')
def get_checklist_summary(inspection_id: UUID, request: Request):
    from app.presentation.api.questions import call
    return call(request.app.state.questions.summary, str(inspection_id))


@router.get('/{inspection_id}/recordings', response_model=list[RecordingRead],
            summary='Исходная запись и видеоответы испытания')
def list_recordings(inspection_id: UUID, request: Request):
    try:
        return request.app.state.inspection_queries.recordings(str(inspection_id))
    except UnknownInspection as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get('/{inspection_id}/recordings/{recording_id}', response_model=RecordingRead,
            summary='Подготовка видео и извлечённые кадры')
def get_recording(inspection_id: UUID, recording_id: UUID, request: Request):
    try:
        return request.app.state.inspection_queries.recording(str(inspection_id), str(recording_id))
    except UnknownInspection as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get('/{inspection_id}/recordings/{recording_id}/content',
            summary='Воспроизвести запись испытания', response_class=FileResponse)
def recording_content(inspection_id: UUID, recording_id: UUID, request: Request):
    try:
        row = request.app.state.inspection_queries.recording(str(inspection_id), str(recording_id))
    except UnknownInspection as exc:
        raise HTTPException(404, str(exc)) from exc
    root = request.app.state.upload_dir.resolve()
    path = (root / row['file_key']).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(404, 'Файл записи не найден')
    types = {'mp4': 'video/mp4', 'mov': 'video/quicktime', 'webm': 'video/webm', 'mkv': 'video/x-matroska',
             'avi': 'video/x-msvideo', 'mp3': 'audio/mpeg', 'wav': 'audio/wav', 'ogg': 'audio/ogg',
             'flac': 'audio/flac', 'm4a': 'audio/mp4'}
    media_type = types.get(row['original_filename'].rsplit('.', 1)[-1].lower(), 'application/octet-stream')
    return FileResponse(path, media_type=media_type, headers={'X-Content-Type-Options': 'nosniff',
                        'Cache-Control': 'private, no-store', 'Content-Security-Policy': "default-src 'none'; sandbox"})
