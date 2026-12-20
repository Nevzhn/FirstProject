from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import os
from uuid import uuid4

import pytest
import httpx

from app.application.documentation import IndexDocumentation, SearchDocumentation
from app.domain.documentation import DocumentChunk, SearchHit
from app.domain.errors import DocumentationNotReady
from app.infrastructure.retrieval.markdown import load_regulation
from app.infrastructure.retrieval.e5 import E5Embeddings
from app.infrastructure.retrieval.qdrant import QdrantDocumentationIndex

DEMO = Path(__file__).resolve().parents[2] / 'demo/documents/DEMO-HINGE-01_v1.md'


def test_demo_sections_and_source_metadata():
    chunks = load_regulation(DEMO)
    assert [c.section_id for c in chunks] == [f'DEMO-{i:02}' for i in range(1,8)]
    assert all(c.model_id == 'DEMO-HINGE-01' and c.document_version == '1.0' for c in chunks)
    assert 'не придумывать' in chunks[3].text
    assert chunks[3].source_file == DEMO.name


def test_index_validates_scope_before_writing():
    chunks = load_regulation(DEMO)
    index = Mock()
    with pytest.raises(ValueError):
        IndexDocumentation(index)([chunks[0], replace(chunks[1], model_id='OTHER')])
    index.replace_document.assert_not_called()
    with pytest.raises(ValueError):
        IndexDocumentation(index)([chunks[0], chunks[0]])


def test_search_requires_explicit_scope():
    index = Mock()
    with pytest.raises(ValueError):
        SearchDocumentation(index)('люфт', '', '1.0')
    SearchDocumentation(index)('люфт', 'DEMO-HINGE-01', '1.0', 3)
    index.search.assert_called_once_with('люфт','DEMO-HINGE-01','1.0',3)


def test_e5_prefixes_normalization_and_no_truncation():
    embedding = E5Embeddings('/unused')
    model = Mock()
    model.max_seq_length = 512
    model.tokenizer.encode.return_value = [1,2]
    model.encode.return_value = SimpleNamespace(tolist=lambda: [[1.0,0.0]])
    embedding._model = model
    embedding.query('люфт')
    model.encode.assert_called_with(['query: люфт'],batch_size=8,normalize_embeddings=True,show_progress_bar=False)
    embedding.documents(['инструкция'])
    assert model.encode.call_args.args[0] == ['passage: инструкция']
    model.tokenizer.encode.return_value = list(range(513))
    with pytest.raises(ValueError,match='512'):
        embedding.query('слишком длинно')


def test_search_api_contract(client):
    chunk = load_regulation(DEMO)[4]
    client.app.state.search_documentation = Mock(return_value=[SearchHit(chunk,0.9)])
    response = client.post('/documentation/search',json={'query':'люфт','model_id':'DEMO-HINGE-01','document_version':'1.0'})
    assert response.status_code == 200
    assert response.json()[0]['chunk']['section_id'] == 'DEMO-05'
    assert client.post('/documentation/search',json={'query':'люфт'}).status_code == 422
    client.app.state.search_documentation.side_effect = DocumentationNotReady('Сначала индексация')
    assert client.post('/documentation/search',json={'query':'люфт','model_id':'DEMO-HINGE-01','document_version':'1.0'}).status_code == 409


def test_real_qdrant_scopes_and_idempotent_reindex():
    url = os.getenv('TEST_QDRANT_URL')
    if not url:
        pytest.skip('Set TEST_QDRANT_URL for Qdrant integration test')
    collection = 'test_' + uuid4().hex
    embedding = SimpleNamespace(documents=lambda texts:[[1.0]+[0.0]*383 for _ in texts],query=lambda text:[1.0]+[0.0]*383)
    index = QdrantDocumentationIndex(url,collection,embedding)
    chunks = load_regulation(DEMO)
    try:
        IndexDocumentation(index)(chunks)
        IndexDocumentation(index)(chunks)
        assert len(index.search('люфт','DEMO-HINGE-01','1.0',10)) == 7
        assert index.search('люфт','OTHER','1.0',10) == []
        assert index.search('люфт','DEMO-HINGE-01','2.0',10) == []
        IndexDocumentation(index)([replace(chunks[0], document_version='2.0')])
        IndexDocumentation(index)(chunks[:2])
        assert len(index.search('люфт','DEMO-HINGE-01','1.0',10)) == 2
        assert len(index.search('люфт','DEMO-HINGE-01','2.0',10)) == 1
    finally:
        httpx.delete(f'{url}/collections/{collection}',trust_env=False).raise_for_status()
