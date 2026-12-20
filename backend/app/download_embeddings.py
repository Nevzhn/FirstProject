"""Download weights once; runtime inference uses the offline shared cache."""
from huggingface_hub import snapshot_download

from app.core.config import get_embedding_cache
from app.infrastructure.retrieval.e5 import MODEL_NAME, MODEL_REVISION


def main():
    path = snapshot_download(MODEL_NAME, revision=MODEL_REVISION, cache_dir=get_embedding_cache(),
                             allow_patterns=['*.json', '*.safetensors', 'sentencepiece.bpe.model', '*.txt'])
    print('Модель сохранена:', path)


if __name__ == '__main__':
    main()
