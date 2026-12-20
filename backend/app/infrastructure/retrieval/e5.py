from threading import RLock

MODEL_NAME = 'intfloat/multilingual-e5-small'
MODEL_REVISION = 'fd1525a9fd15316a2d503bf26ab031a61d056e98'
MODEL_ID = MODEL_NAME + '@' + MODEL_REVISION
DIMENSION = 384


class E5Embeddings:
    def __init__(self, cache_dir: str):
        self.cache_dir = cache_dir
        self._model = None
        self._lock = RLock()

    def _encode(self, texts: list[str], prefix: str) -> list[list[float]]:
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(MODEL_NAME, device='cpu', cache_folder=self.cache_dir, revision=MODEL_REVISION, local_files_only=True)
                self._model.max_seq_length = 512
            inputs = [prefix + text for text in texts]
            for text in inputs:
                count = len(self._model.tokenizer.encode(text, truncation=False))
                if count > self._model.max_seq_length:
                    raise ValueError('Текст превышает 512 токенов: разбейте раздел, скрытое обрезание запрещено')
            return self._model.encode(inputs, batch_size=8, normalize_embeddings=True, show_progress_bar=False).tolist()

    def documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts, 'passage: ')

    def query(self, text: str) -> list[float]:
        return self._encode([text], 'query: ')[0]
