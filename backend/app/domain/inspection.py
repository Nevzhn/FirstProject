from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum


class InspectionStatus(StrEnum):
    PENDING = 'pending'
    PROCESSING = 'processing'
    COMPLETED = 'completed'
    FAILED = 'failed'


@dataclass(frozen=True)
class ProcessingResult:
    text: str
    checklist_data: dict | None = None
    duration_seconds: float | None = None
    media_metadata: dict | None = None
    transcription: dict | None = None
    visual_observations: list[dict] | None = None
    event_observations: list[dict] | None = None


@dataclass(frozen=True)
class PreparedRecording:
    duration_seconds: float
    metadata: dict


@dataclass
class Inspection:
    id: str
    file_key: str
    original_filename: str
    documentation_profile: str | None = None
    status: InspectionStatus = InspectionStatus.PENDING
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    performed_at: datetime | None = None
    duration_seconds: float | None = None
    prosthesis_model: str | None = None
    processing_stage: str = 'queued'
    processed_frames: int = 0
    total_frames: int = 0
    attempts: int = 0
    error: str | None = None
    media_metadata: dict | None = None
    transcription: dict | None = None
    visual_observations: list[dict] | None = None
    event_observations: list[dict] | None = None

    @property
    def terminal(self) -> bool:
        return self.status in (InspectionStatus.COMPLETED, InspectionStatus.FAILED)

    def start(self, max_attempts: int) -> bool:
        if self.terminal:
            return False
        if self.attempts >= max_attempts:
            self.status = InspectionStatus.FAILED
            self.processing_stage = 'failed'
            self.error = 'Исчерпан лимит попыток после прерывания обработки'
            return False
        self.status = InspectionStatus.PROCESSING
        self.processing_stage = 'extracting_media'
        self.processed_frames = self.total_frames = 0
        self.error = None
        self.attempts += 1
        return True

    def fail(self, reason: str, max_attempts: int, *, permanent: bool = False) -> None:
        if self.status != InspectionStatus.PROCESSING:
            raise ValueError('Ошибка допустима только во время обработки')
        self.error = reason[:2000]
        self.status = InspectionStatus.FAILED if permanent or self.attempts >= max_attempts else InspectionStatus.PENDING

        self.processing_stage = 'failed' if self.terminal else 'queued'

    def complete(self, result: ProcessingResult) -> None:
        if self.status != InspectionStatus.PROCESSING:
            raise ValueError('Завершить можно только обрабатываемое испытание')
        if result.duration_seconds is not None:
            self.duration_seconds = result.duration_seconds
        self.media_metadata = result.media_metadata
        self.transcription = result.transcription
        self.visual_observations = result.visual_observations
        self.event_observations = result.event_observations
        self.processing_stage = 'completed'
        self.status = InspectionStatus.COMPLETED
        self.error = None


@dataclass(frozen=True)
class Checklist:
    inspection: Inspection
    text: str
    data: dict | None = None
