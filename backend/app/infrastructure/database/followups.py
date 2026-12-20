from sqlalchemy import select
from app.infrastructure.database.models import Followup


class SqlAlchemyFollowupRepository:
    def __init__(self, session):
        self.session = session

    def get(self, followup_id):
        row = self.session.get(Followup, followup_id)
        return dict(row.state) if row else None

    def list(self, inspection_id):
        return [dict(row.state) for row in self.session.scalars(
            select(Followup).where(Followup.inspection_id == inspection_id).order_by(Followup.id))]

    def save(self, state):
        self.session.merge(Followup(id=state['id'], inspection_id=state['inspection_id'],
                                    task_key=state['task_key'], state=state))
        self.session.flush()
