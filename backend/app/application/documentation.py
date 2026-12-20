from app.application.ports import DocumentationIndex
from app.domain.documentation import DocumentChunk, SearchHit


class IndexDocumentation:
    def __init__(self, index: DocumentationIndex):
        self.index = index

    def __call__(self, chunks: list[DocumentChunk]) -> int:
        if not chunks or any(not chunk.text.strip() for chunk in chunks):
            raise ValueError('Документ должен содержать непустые разделы')
        scopes = {(c.document_id, c.document_version, c.model_id) for c in chunks}
        if len(scopes) != 1 or len({c.section_id for c in chunks}) != len(chunks):
            raise ValueError('Одна операция индексирует одну версию документа с уникальными разделами')
        self.index.replace_document(chunks)
        return len(chunks)


class SearchDocumentation:
    def __init__(self, index: DocumentationIndex):
        self.index = index

    def __call__(self, query: str, model_id: str, document_version: str, limit: int = 3) -> list[SearchHit]:
        if not query.strip() or not model_id.strip() or not document_version.strip() or not 1 <= limit <= 10:
            raise ValueError('Нужны запрос, явная модель, версия документа и limit от 1 до 10')
        return self.index.search(query.strip(), model_id.strip(), document_version.strip(), limit)
