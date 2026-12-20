from dataclasses import asdict
from uuid import NAMESPACE_URL, uuid5

import httpx

from app.domain.errors import DocumentationNotReady, DocumentationUnavailable
from app.domain.documentation import DocumentChunk, SearchHit
from app.infrastructure.retrieval.e5 import DIMENSION, MODEL_ID


class QdrantDocumentationIndex:
    def __init__(self, url: str, collection: str, embeddings):
        self.url = url.rstrip('/')
        self.collection = collection
        self.embeddings = embeddings

    def _filter(self, **fields):
        return {'must': [{'key': key, 'match': {'value': value}} for key, value in fields.items()]}

    def replace_document(self, chunks: list[DocumentChunk]) -> None:
        vectors = self.embeddings.documents([chunk.text for chunk in chunks])
        first = chunks[0]
        points = []
        for chunk, vector in zip(chunks, vectors, strict=True):
            key = '/'.join((chunk.model_id, chunk.document_id, chunk.document_version, chunk.section_id))
            points.append({'id': str(uuid5(NAMESPACE_URL, key)), 'vector': vector,
                           'payload': {**asdict(chunk), 'embedding_model': MODEL_ID}})
        with httpx.Client(base_url=self.url, trust_env=False, timeout=30) as client:
            response = client.get(f'/collections/{self.collection}')
            if response.status_code == 404:
                client.put(f'/collections/{self.collection}', json={'vectors': {'size': DIMENSION, 'distance': 'Cosine'}}).raise_for_status()
            else:
                response.raise_for_status()
                config = response.json()['result']['config']['params']['vectors']
                if config.get('size') != DIMENSION or config.get('distance') != 'Cosine':
                    raise ValueError('Коллекция использует другую размерность/метрику; создайте отдельную коллекцию')
            client.put(f'/collections/{self.collection}/points', params={'wait': 'true'}, json={'points': points}).raise_for_status()
            # Idempotent IDs; remove obsolete sections only within this exact document scope.
            scope = self._filter(model_id=first.model_id, document_id=first.document_id, document_version=first.document_version)
            scope['must_not'] = [{'has_id': [point['id'] for point in points]}]
            client.post(f'/collections/{self.collection}/points/delete', params={'wait': 'true'}, json={'filter': scope}).raise_for_status()

    def search(self, query: str, model_id: str, document_version: str, limit: int) -> list[SearchHit]:
        try:
            return self._search(query, model_id, document_version, limit)
        except httpx.HTTPError as exc:
            raise DocumentationUnavailable('Поисковое хранилище недоступно') from exc

    def _search(self, query: str, model_id: str, document_version: str, limit: int) -> list[SearchHit]:
        with httpx.Client(base_url=self.url, trust_env=False, timeout=30) as client:
            response = client.get(f'/collections/{self.collection}')
            if response.status_code == 404:
                raise DocumentationNotReady('Сначала выполните индексацию документации')
            response.raise_for_status()
            vector = self.embeddings.query(query)
            response = client.post(f'/collections/{self.collection}/points/query', json={
                'query': vector, 'limit': limit, 'with_payload': True,
                'filter': self._filter(model_id=model_id, document_version=document_version, embedding_model=MODEL_ID),
            })
            response.raise_for_status()
            hits = []
            for point in response.json()['result']['points']:
                payload = dict(point['payload'])
                payload.pop('embedding_model', None)
                hits.append(SearchHit(DocumentChunk(**payload), point['score']))
            return hits
