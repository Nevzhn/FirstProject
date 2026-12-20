# GigaAM long-form на Legion

Backend отправляет один полный WAV. На сервере выполняются VAD, разделение речи и `transcribe_longform()`. ASR — на GPU по одному сегменту (`fr_batch_size=1`), штатный GigaAM VAD — на CPU. Это начальные настройки для GPU с 8 ГиБ VRAM; фактическое потребление памяти нужно проверить на Legion.

## Обновление работающего сервера

Скопируй **оба** файла `Dockerfile` и `server.py` из этой папки в `~/pytho/gigaam-server` на Legion. Старый сервер с ограничением 25 секунд несовместим с новым клиентом backend.

На Legion:

```bash
cd ~/pytho/gigaam-server
docker build -t gigaam-server:dev .
docker rm -f gigaam-server
docker run -d --name gigaam-server --gpus all -p 8001:8000 \
  --mount type=volume,source=gigaam-cache,target=/root/.cache/gigaam \
  gigaam-server:dev
docker logs -f gigaam-server
```

При необходимости добавляй `sudo` перед Docker. Volume `gigaam-cache` сохраняется при пересоздании контейнера. При первом запуске дополнительно скачиваются веса VAD. Дождись `Application startup complete`.

```bash
curl http://localhost:8001/health
curl -X POST http://localhost:8001/transcribe -F 'file=@audio/test.wav'
```

В `/health` должно быть `"mode":"longform"`. Затем проверь WAV длиннее 30 секунд (не обрезанный предыдущей тестовой командой). Сервер возвращает `text`, `model`, `duration_seconds` и `segments` с `start_seconds`, `end_seconds`, `text`. Для тишины возможны пустой текст и пустой список сегментов.

## Ограничения и настройки

- Вход: PCM WAV, 16 бит, моно, 16000 Гц. Проверяются размер, заголовок и наличие всех заявленных аудиоданных.
- `ASR_MAX_AUDIO_SECONDS`: по умолчанию 3600 секунд.
- `ASR_MAX_UPLOAD_BYTES`: по умолчанию 134217728 (128 МиБ). Час такого WAV занимает около 115 МБ и укладывается в лимит.
- Это ограничения сервиса на **весь файл**, не порог модели. Они настраиваются через `docker run -e ИМЯ=значение`. Backend пока отдельно ограничивает исходную запись одним часом.
- Long-form использует речевые сегменты не длиннее 30 секунд, а не произвольное разрезание исходного файла каждые 20 секунд. Сегментация и её погрешности зависят от VAD.
- Один процесс Uvicorn, один запрос на распознавание одновременно. При занятости модель отвечает `503` с `Retry-After`, запрос не ставится в дополнительную очередь внутри ASR.
- Веса GigaAM и VAD загружаются при старте. Отсутствие CUDA или недоступность весов не маскируются готовым статусом.
- Dockerfile закрепляет GigaAM на commit `323ca6982c2238f9a7dd728e769dce09e1bcb908`. Источники: [long-form API](https://github.com/salute-developers/GigaAM/blob/323ca6982c2238f9a7dd728e769dce09e1bcb908/gigaam/model.py), [VAD](https://github.com/salute-developers/GigaAM/blob/323ca6982c2238f9a7dd728e769dce09e1bcb908/gigaam/vad_utils.py).
- Сервис предназначен для доверенной локальной сети: аутентификации и TLS пока нет.

В `backend/.env` замените `model-server` на адрес компьютера с моделями. Backend использует `GIGAAM_URL=http://model-server:8001` и `GIGAAM_TIMEOUT_SECONDS=1800` (тайм-аут ожидания ответа). При сетевом сбое повторяется весь запрос, частичный результат не сохраняется. HTTP-тайм-аут не отменяет вычисление, уже запущенное на сервере.

## Отметки слов

Текущий `server.py` вызывает `transcribe_longform(..., word_timestamps=True)` и дополнительно возвращает `words` с полями `text`, `start_seconds`, `end_seconds`. Это оценённые моделью временные границы слов относительно начала исходного WAV. Речевые `segments` сохраняются как раньше.

Для обновления достаточно заменить `server.py`, затем пересобрать образ и пересоздать контейнер по командам выше. Dockerfile и закреплённая версия GigaAM уже поддерживают этот режим. `/health` должен вернуть `word_timestamps=true`. Backend использует эти отметки для поиска ключевых слов и выбора кадров; на сервере кадры не извлекаются.
