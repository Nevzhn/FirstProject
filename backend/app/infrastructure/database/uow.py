from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.errors import InspectionBusy
from app.infrastructure.database.repositories import SqlAlchemyInspectionRepository, RecordingRepository
from app.infrastructure.database.models import OutboxMessage
from app.infrastructure.messaging.rabbitmq import WORK_QUEUE, FAILED_QUEUE


class SqlAlchemyUnitOfWork:
    def __init__(self, session: Session):
        self.session = session
        self.recordings = RecordingRepository(session)
        self.inspections = SqlAlchemyInspectionRepository(session)
        from app.infrastructure.database.followups import SqlAlchemyFollowupRepository
        self.followups = SqlAlchemyFollowupRepository(session)
        from app.infrastructure.database.task_answers import SqlAlchemyTaskAnswerRepository
        self.task_answers = SqlAlchemyTaskAnswerRepository(session)

    def enqueue(self, inspection_id: str, *, recording_id: str | None = None, failed: bool = False) -> None:
        self.session.add(OutboxMessage(inspection_id=inspection_id, recording_id=recording_id, destination=FAILED_QUEUE if failed else WORK_QUEUE))

    def commit(self) -> None:
        self.session.commit()


class SqlAlchemyUnitOfWorkFactory:
    def __init__(self, engine):
        self.engine = engine

    @contextmanager
    def __call__(self, inspection_id: str | None = None):
        # Session-level advisory lock survives commits made during processing.
        with self.engine.connect() as connection:
            locked = False
            try:
                if inspection_id is not None:
                    locked = connection.scalar(text('SELECT pg_try_advisory_lock(hashtextextended(:id, 0))'), {'id': inspection_id})
                    connection.commit()
                    if not locked:
                        raise InspectionBusy(inspection_id)
                with Session(bind=connection, expire_on_commit=False) as session:
                    try:
                        yield SqlAlchemyUnitOfWork(session)
                    finally:
                        session.rollback()
            finally:
                if locked:
                    try:
                        connection.rollback()
                        connection.execute(text('SELECT pg_advisory_unlock(hashtextextended(:id, 0))'), {'id': inspection_id})
                        connection.commit()
                    except Exception:
                        # Never return a connection with an unknown lock state to the pool.
                        connection.invalidate()
                        raise
