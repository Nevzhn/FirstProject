"""Send the complete WAV to GigaAM; segmentation is owned by the ASR server."""
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import get_gigaam_url, get_gigaam_timeout


class TranscriptionError(RuntimeError):
    pass


class ASRSegment(BaseModel):
    start_seconds: float = Field(ge=0, allow_inf_nan=False)
    end_seconds: float = Field(gt=0, allow_inf_nan=False)
    text: str

    @model_validator(mode='after')
    def valid_interval(self):
        if self.end_seconds <= self.start_seconds:
            raise ValueError('Некорректный интервал речи')
        return self


class ASRResponse(BaseModel):
    model_config = ConfigDict(extra='ignore')
    text: str
    duration_seconds: float = Field(gt=0, allow_inf_nan=False)
    model: str = Field(min_length=1)
    segments: list[ASRSegment]
    words: list[ASRSegment] | None = None

    @model_validator(mode='after')
    def valid_timestamps(self):
        previous_start = -1.0
        for segment in self.segments:
            if segment.end_seconds > self.duration_seconds + 0.1 or segment.start_seconds < previous_start:
                raise ValueError('Временные отметки не соответствуют записи')
            previous_start = segment.start_seconds
        previous_word = -1.0
        for word in self.words or []:
            if word.end_seconds > self.duration_seconds + 0.1 or word.start_seconds < previous_word:
                raise ValueError('Некорректные временные отметки слов')
            previous_word = word.start_seconds
        return self


def transcribe_audio(path: Path, *, client: httpx.Client | None = None) -> dict:
    if client is None:
        url = get_gigaam_url()
        if not url:
            raise TranscriptionError('Задайте GIGAAM_URL для worker: адрес сервера распознавания')
        with httpx.Client(base_url=url.rstrip('/') + '/', trust_env=False,
                          timeout=httpx.Timeout(get_gigaam_timeout(), connect=5)) as owned:
            return transcribe_audio(path, client=owned)
    try:
        with path.open('rb') as audio:
            response = client.post('transcribe', files={'file': ('audio.wav', audio, 'audio/wav')})
        response.raise_for_status()
        result = ASRResponse.model_validate(response.json())
    except (httpx.HTTPError, ValueError) as exc:
        raise TranscriptionError(f'GigaAM: ошибка распознавания записи ({type(exc).__name__})') from exc
    return result.model_dump()
