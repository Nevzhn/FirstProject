from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from app.application.followups import FollowupError
from app.domain.errors import EmptyRecording, RecordingTooLarge, InspectionBusy, UnknownInspection, ChecklistNotReady
from app.presentation.api.schemas import QuestionRead, AnswerRead

router = APIRouter(prefix='/inspections/{inspection_id}/questions', tags=['Вопросы и ответы'])


def call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except UnknownInspection as exc:
        raise HTTPException(404, str(exc)) from exc
    except (FollowupError, InspectionBusy, ChecklistNotReady) as exc:
        raise HTTPException(409, str(exc)) from exc
    except EmptyRecording as exc:
        raise HTTPException(422, str(exc)) from exc
    except RecordingTooLarge as exc:
        raise HTTPException(413, str(exc)) from exc


@router.get('', response_model=list[QuestionRead], summary='Какие вопросы есть по испытанию')
def list_questions(inspection_id: UUID, request: Request):
    return call(request.app.state.questions.summary, str(inspection_id))['questions']


@router.post('/{question_id}/answers', response_model=AnswerRead,
             responses={202: {'model': AnswerRead, 'description': 'Видео принято в обработку'}},
             summary='Ответить на вопрос: файл либо choice и comment')
def answer(inspection_id: UUID, question_id: str, request: Request, response: Response,
           file: Annotated[UploadFile | None, File()] = None,
           choice: Annotated[str | None, Form(max_length=30)] = None,
           comment: Annotated[str, Form(max_length=2000)] = ''):
    try:
        result = call(request.app.state.questions.answer, str(inspection_id), question_id,
                      (choice.strip() or None) if choice is not None else None, comment.strip(),
                      file, request.app.state.max_upload_bytes)
        response.status_code = 202 if result['material_id'] else 200
        response.headers['Location'] = result['summary_url']
        return result
    finally:
        if file is not None:
            file.file.close()
