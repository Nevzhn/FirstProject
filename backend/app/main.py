from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app.bootstrap import build_submit_recording, build_create_inspection, build_queries, build_documentation_index, build_followups, build_task_answers
from app.application.documentation import SearchDocumentation
from app.presentation.api.documentation import router as documentation_router
from app.core.config import MAX_UPLOAD_BYTES, get_data_dir, get_database_url
from app.infrastructure.database.connection import make_database
from app.presentation.api.routes import router


def create_app(data_dir: Path | None = None, database_url: str | None = None) -> FastAPI:
    directory = data_dir if data_dir is not None else get_data_dir()
    directory = directory.resolve()
    engine, session_factory = make_database(database_url or get_database_url())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        directory.mkdir(parents=True, exist_ok=True)
        app.state.upload_dir.mkdir(parents=True, exist_ok=True)
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title='Анализ испытаний протезов', lifespan=lifespan)
    app.state.session_factory = session_factory
    app.state.create_inspection = build_create_inspection(engine, directory / "uploads")
    app.state.inspection_queries = build_queries(engine)
    app.state.upload_dir = directory / 'uploads'
    app.state.max_upload_bytes = MAX_UPLOAD_BYTES
    app.state.followups = build_followups(engine)
    app.state.task_answers = build_task_answers(engine)
    from app.application.questions import Questions
    app.state.questions = Questions(app.state.inspection_queries, app.state.followups,
                                    app.state.task_answers, build_submit_recording(engine, app.state.upload_dir))
    from app.presentation.api.questions import router as questions_router
    app.include_router(questions_router)
    app.include_router(router)
    app.include_router(documentation_router)
    app.state.search_documentation = SearchDocumentation(build_documentation_index())
    return app


app = create_app()
