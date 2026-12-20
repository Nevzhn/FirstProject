from dataclasses import dataclass
from datetime import datetime

from app.domain.inspection import InspectionStatus


@dataclass
class Recording:
    id: str
    inspection_id: str
    followup_id: str | None
    file_key: str
    original_filename: str
    created_at: datetime
    status: InspectionStatus = InspectionStatus.PENDING
    attempts: int = 0
    duration_seconds: float | None = None
    media_metadata: dict | None = None
    error: str | None = None

    @property
    def kind(self):
        return 'additional' if self.followup_id else 'original'
