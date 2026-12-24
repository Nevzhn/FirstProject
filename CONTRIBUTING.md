# Разработка

Работайте из корня репозитория в отдельной ветке. Перед отправкой проверьте `git diff --cached --stat` и `git diff --cached --check`. Не добавляйте локальные адреса, файлы испытаний, дампы, токены и `.env`.

## Python

Рабочая платформа бэкенда — Linux x86-64, Python 3.12. Для установки используйте uv. Для тестов обработки видео нужны ffmpeg и ffprobe.

```bash
uv sync --project backend --locked
backend/.venv/bin/python -m pytest -q -rs
```

Без `TEST_DATABASE_URL`, `TEST_RABBITMQ_URL` и `TEST_QDRANT_URL` соответствующие проверки пропускаются. Задавайте URL только для отдельных тестовых сервисов. Для PostgreSQL используйте драйвер `postgresql+psycopg` и пользователя с правом создавать схемы. Сборка интерфейса выполняется командой `cd frontend && npm ci && npm run build`.

Изменяйте зависимости через `uv add --project backend`, коммитьте pyproject.toml и uv.lock вместе. Для [OpenCV](backend/app/infrastructure/motion/README.md) предусмотрена отдельная группа motion. Синтетическая проверка Qwen на работающем стенде запускается из корня.

```bash
docker compose exec -T worker python - --position < tests/benchmarks/probe_qwen.py
```

## Границы модулей

- В `backend/app/domain` размещайте правила предметной области. Сценарии использования относятся к `application`, работа с внешними системами — к `infrastructure`.
- HTTP-контракты находятся в `presentation`, сборка зависимостей — в `bootstrap`. Запуск API идёт через `main.py`, фоновых процессов через `workers`, разовых команд через `cli`.
- Тесты без внешних сервисов размещайте в `tests/unit`, проверки взаимодействия компонентов в `tests/integration`. Ручные эксперименты относятся к `tests/benchmarks`, воспроизводимые обезличенные данные к `tests/fixtures`.
- При изменении регламента проверяйте идентификаторы модели, версии и разделов. Разрешайте в .gitignore только конкретные документы для индексации.
- После изменения Docker сверяйте `docker compose --profile tools config -q`, пути монтирования и инструкции запуска. Новые переменные для пользователя описывайте в .env.example.
