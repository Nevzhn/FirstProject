"""Long-form GigaAM service: VAD and segmentation live next to the model."""
import os
import wave
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from fastapi import FastAPI, File, HTTPException, UploadFile

MODEL_NAME = 'v3_e2e_ctc'
MAX_AUDIO_SECONDS = float(os.getenv('ASR_MAX_AUDIO_SECONDS', '3600'))
MAX_UPLOAD_BYTES = int(os.getenv('ASR_MAX_UPLOAD_BYTES', str(128 * 1024 * 1024)))


def load_models():
    import gigaam
    # Keep VAD on CPU to leave GPU memory for ASR on the 8-GiB laptop.
    return gigaam.load_model(MODEL_NAME, device='cuda'), gigaam.load_model('vad', device='cpu')


def create_app(model_loader=load_models, *, max_audio_seconds=MAX_AUDIO_SECONDS,
               max_upload_bytes=MAX_UPLOAD_BYTES):
    gpu_lock = Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.model, app.state.vad = model_loader()
        try:
            yield
        finally:
            del app.state.model
            del app.state.vad

    app = FastAPI(title='GigaAM long-form server', lifespan=lifespan)

    @app.get('/health')
    def health():
        return {'status': 'ready', 'model': MODEL_NAME, 'mode': 'longform', 'word_timestamps': True,
                'max_audio_seconds': max_audio_seconds, 'max_upload_bytes': max_upload_bytes}

    @app.post('/transcribe')
    def transcribe(file: UploadFile = File(...)):
        try:
            with TemporaryDirectory() as directory:
                path = Path(directory) / 'audio.wav'
                size = 0
                with path.open('wb') as output:
                    while chunk := file.file.read(1024 * 1024):
                        size += len(chunk)
                        if size > max_upload_bytes:
                            raise HTTPException(413, 'Превышен размер аудиофайла')
                        output.write(chunk)
                try:
                    with wave.open(str(path), 'rb') as audio:
                        rate = audio.getframerate()
                        duration = audio.getnframes() / rate
                        valid = (rate == 16000 and audio.getnchannels() == 1
                                 and audio.getsampwidth() == 2 and audio.getcomptype() == 'NONE')
                        # Check that the WAV data matches the length declared by its header.
                        actual_bytes = 0
                        while data := audio.readframes(16000 * 10):
                            actual_bytes += len(data)
                        complete = actual_bytes == audio.getnframes() * audio.getnchannels() * audio.getsampwidth()
                except (wave.Error, EOFError, ZeroDivisionError):
                    raise HTTPException(422, 'Не удалось прочитать WAV')
                if not valid or not complete or not 0 < duration <= max_audio_seconds:
                    raise HTTPException(422, f'Нужен целый PCM WAV: 16 бит, моно, 16 кГц, до {max_audio_seconds:g} с')
                # Reject excess concurrent work rather than accumulating GPU requests.
                if not gpu_lock.acquire(blocking=False):
                    raise HTTPException(503, 'Модель занята', headers={'Retry-After': '5'})
                try:
                    def vad(waveform):
                        return app.state.vad.speech_probs(waveform, batch_size=1).numpy()
                    result = app.state.model.transcribe_longform(
                        str(path), fr_batch_size=1, fr_num_workers=0,
                        strict_limit_duration=30.0, vad=vad, word_timestamps=True,
                    )
                finally:
                    gpu_lock.release()
                segments = [{'start_seconds': segment.start, 'end_seconds': segment.end,
                             'text': segment.text} for segment in result.segments]
                return {'text': ' '.join(s['text'] for s in segments),
                        'duration_seconds': duration, 'model': MODEL_NAME, 'segments': segments,
                        'words': [{'start_seconds': word.start, 'end_seconds': word.end, 'text': word.text}
                                  for segment in result.segments for word in (segment.words or [])]}
        finally:
            file.file.close()

    return app


app = create_app()
