"""Composition helpers for integration tests, not application code."""
from app.application.processing import ProcessInspection
from app.bootstrap import build_process_inspection
from app.infrastructure.database.uow import SqlAlchemyUnitOfWorkFactory


def process_inspection(engine, inspection_id, upload_dir, analyzer=None):
    if analyzer is None:
        use_case = build_process_inspection(engine, upload_dir)
    else:
        use_case = ProcessInspection(SqlAlchemyUnitOfWorkFactory(engine), lambda key, report: analyzer(upload_dir / key))
    use_case(inspection_id)
