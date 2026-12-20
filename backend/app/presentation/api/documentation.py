from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.domain.errors import DocumentationNotReady, DocumentationUnavailable

router = APIRouter(prefix='/documentation', tags=['documentation'])


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    model_id: str = Field(min_length=1)
    document_version: str = Field(min_length=1)
    limit: int = Field(default=3, ge=1, le=10)


class ChunkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    document_id: str
    document_version: str
    model_id: str
    section_id: str
    title: str
    text: str
    source_file: str


class HitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    chunk: ChunkRead
    score: float


@router.post('/search', response_model=list[HitRead])
def search_documentation(body: SearchRequest, request: Request):
    try:
        return request.app.state.search_documentation(body.query, body.model_id, body.document_version, body.limit)
    except DocumentationNotReady as exc:
        raise HTTPException(409, str(exc)) from exc
    except DocumentationUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
