from pathlib import Path

from app.infrastructure.asr import gigaam


class GigaAMSpeechRecognizer:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir

    def transcribe(self, audio_key: str) -> dict:
        return gigaam.transcribe_audio(self.data_dir / audio_key)
