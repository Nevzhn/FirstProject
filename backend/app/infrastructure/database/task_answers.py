from sqlalchemy import select
from app.infrastructure.database.models import TaskAnswer


class SqlAlchemyTaskAnswerRepository:
    def __init__(self, session):
        self.session = session

    def list(self, inspection_id):
        return [dict(row.state) for row in self.session.scalars(
            select(TaskAnswer).where(TaskAnswer.inspection_id == inspection_id))]

    def save(self, state):
        self.session.merge(TaskAnswer(inspection_id=state['inspection_id'], task_key=state['task_key'], state=state))
        self.session.flush()
