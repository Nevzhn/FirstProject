from dataclasses import dataclass


@dataclass(frozen=True)
class DocumentChunk:
    document_id: str
    document_version: str
    model_id: str
    section_id: str
    title: str
    text: str
    source_file: str


@dataclass(frozen=True)
class SearchHit:
    chunk: DocumentChunk
    score: float
