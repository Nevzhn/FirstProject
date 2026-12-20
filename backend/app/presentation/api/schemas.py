from app.domain.workflow import WorkflowStatus
from app.domain.task_answers import ResponseKind
from typing import Literal
from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.domain.inspection import InspectionStatus


class InspectionCreate(BaseModel):
    documentation_profile: Literal["DEMO-HINGE-01@1.0"] | None = None
    performed_at: AwareDatetime | None = None
    duration_seconds: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class FrameRead(BaseModel):
    file_key: str
    requested_timestamp_seconds: float


class KeywordEventRead(BaseModel):
    keyword: str
    word: str
    start_seconds: float
    end_seconds: float
    window_start_seconds: float
    window_end_seconds: float
    frame_timestamps: list[float]


class MediaMetadataRead(BaseModel):
    duration_seconds: float
    has_video: bool
    has_audio: bool
    audio_file_key: str | None
    frames: list[FrameRead]
    manifest_file_key: str
    keyword_events: list[KeywordEventRead] = Field(default_factory=list)
    frame_selection_mode: str | None = None
    frame_budget_limited: bool = False


class TranscriptionSegmentRead(BaseModel):
    start_seconds: float
    end_seconds: float
    text: str


class TranscriptionRead(BaseModel):
    text: str
    model: str
    duration_seconds: float
    segments: list[TranscriptionSegmentRead]
    words: list[TranscriptionSegmentRead] | None = None


class VisualObservationRead(BaseModel):
    file_key: str
    requested_timestamp_seconds: float
    description: str
    model: str


class FrameAssessmentRead(BaseModel):
    file_key: str
    requested_timestamp_seconds: float
    status: Literal['visible', 'not_visible', 'uncertain']
    evidence: str
    model: str


class EventObservationRead(KeywordEventRead):
    event_id: str
    event_kind: str | None = None
    full_statement: str | None = None
    statement_kind: str = "unclassified"
    statement: str
    statement_start_seconds: float
    statement_end_seconds: float
    assessment_scope: Literal['target_visibility', 'audio_review']
    status: Literal['visible', 'not_visible', 'uncertain']
    reason: str
    frame_assessments: list[FrameAssessmentRead]


class InspectionListItem(BaseModel):
    processing_stage: str
    processed_frames: int
    total_frames: int
    workflow_status: WorkflowStatus
    progress: dict[str, int] | None
    requires_your_response: bool
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: InspectionStatus
    created_at: datetime
    duration_seconds: float | None
    original_filename: str


class InspectionRead(InspectionListItem):
    performed_at: datetime | None
    event_observations: list[EventObservationRead] | None
    visual_observations: list[VisualObservationRead] | None
    transcription: TranscriptionRead | None
    media_metadata: MediaMetadataRead | None
    documentation_profile: str | None
    prosthesis_model: str | None
    error: str | None



class ChecklistSourceRead(BaseModel):
    document_id: str
    document_version: str
    model_id: str
    section_id: str
    title: str
    text: str
    source_file: str


class ChecklistItemRead(BaseModel):
    response_kind: ResponseKind | None = None
    details: list[dict] = Field(default_factory=list)
    observation: dict
    status: Literal['требуется проверка', 'недостаточно данных']
    action: str
    reason: str
    source: ChecklistSourceRead
    generator_model: str
    proposal_origin: Literal["llm", "demo_policy"] = "llm"
    requirement_quote: str | None = None


class ChecklistDataRead(BaseModel):
    generation_review_required: bool = False
    mode: Literal['rag_demo', 'missing_profile']
    profile: str | None
    items: list[ChecklistItemRead]
    observations_truncated: bool


class ChecklistRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    inspection: InspectionRead
    text: str
    data: ChecklistDataRead | None = None


class ChecklistTimeRangeRead(BaseModel):
    start_seconds: float
    end_seconds: float


class ChecklistTaskRead(BaseModel):
    answer_url: str | None = None
    answer_choices: list[str] = Field(default_factory=list)
    text_answer: dict | None = None
    initial_status: str
    resolution: str
    resolved: bool
    response_supported: bool
    requires_your_response: bool
    question_id: str | None = None
    confirmation: dict | None
    number: int
    action: str
    reason: str
    status: str
    time_ranges: list[ChecklistTimeRangeRead]
    observation_count: int
    source: str


class FrameCheck(BaseModel):
    seconds: float
    status: Literal['visible', 'not_visible', 'uncertain']


class QuestionRead(BaseModel):
    frame_checks: list[FrameCheck]
    attempt: int
    reason: str | None
    id: str
    task_number: int
    status: str
    question: str
    requires_your_response: bool
    expected_response: Literal['video', 'confirmation', 'text_choice'] | None
    choices: list[dict[str, str]]
    answer_url: str | None
    latest_material_id: UUID | None


class AnswerRead(BaseModel):
    workflow_status: WorkflowStatus
    message: str
    material_id: UUID | None
    recording_url: str | None
    summary_url: str
    questions_url: str
    requires_your_response: bool
    next_action: QuestionRead | None


class Highlight(BaseModel):
    seconds: float
    text: str


class InspectionReport(BaseModel):
    outcome: str
    findings: list[str]
    highlights: list[Highlight]
    next_step: str | None


class ChecklistSummaryRead(BaseModel):
    report: InspectionReport
    workflow_status: WorkflowStatus
    questions: list[QuestionRead] = Field(default_factory=list)
    progress: dict[str, int]
    all_tasks_resolved: bool
    observations_truncated: bool
    incomplete_explanation: str
    requires_your_response: bool = False
    next_action: QuestionRead | None = None
    inspection_id: UUID
    message: str
    status_explanation: str
    tasks: list[ChecklistTaskRead]
    incomplete: bool
    details_url: str


class RecordingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    inspection_id: UUID
    kind: Literal['original', 'additional']
    question_id: str | None
    original_filename: str
    created_at: datetime
    status: InspectionStatus
    duration_seconds: float | None
    media_metadata: MediaMetadataRead | None
    error: str | None
