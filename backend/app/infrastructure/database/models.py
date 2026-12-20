from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


from app.domain.inspection import InspectionStatus


class Base(DeclarativeBase):
    pass


class Inspection(Base):
    __tablename__ = 'inspections'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    status: Mapped[InspectionStatus] = mapped_column(Enum(InspectionStatus), default=InspectionStatus.PENDING)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    performed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    event_observations: Mapped[list[dict] | None] = mapped_column(JSON)
    visual_observations: Mapped[list[dict] | None] = mapped_column(JSON)
    transcription: Mapped[dict | None] = mapped_column(JSON)
    media_metadata: Mapped[dict | None] = mapped_column(JSON)
    documentation_profile: Mapped[str | None] = mapped_column(String(100))
    prosthesis_model: Mapped[str | None] = mapped_column(String(255))
    file_key: Mapped[str] = mapped_column(String(255))
    original_filename: Mapped[str] = mapped_column(String(255))
    processing_stage: Mapped[str] = mapped_column(String(32), server_default='queued')
    processed_frames: Mapped[int] = mapped_column(Integer, server_default='0')
    total_frames: Mapped[int] = mapped_column(Integer, server_default='0')
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)
    checklist: Mapped['Checklist | None'] = relationship(back_populates='inspection', cascade='all, delete-orphan')


class Checklist(Base):
    __tablename__ = 'checklists'

    inspection_id: Mapped[str] = mapped_column(ForeignKey('inspections.id'), primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSON)
    inspection: Mapped[Inspection] = relationship(back_populates='checklist')


class OutboxMessage(Base):
    __tablename__ = 'outbox_messages'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    inspection_id: Mapped[str] = mapped_column(ForeignKey('inspections.id'), nullable=False)
    recording_id: Mapped[str | None] = mapped_column(ForeignKey('recordings.id'))
    destination: Mapped[str] = mapped_column(String(100), nullable=False, default='inspections')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class Followup(Base):
    __tablename__ = 'followups'
    __table_args__ = (UniqueConstraint('inspection_id', 'task_key', name='uq_followup_task'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    inspection_id: Mapped[str] = mapped_column(ForeignKey('inspections.id'), index=True)
    task_key: Mapped[str] = mapped_column(String(64))
    state: Mapped[dict] = mapped_column(JSON)


class Recording(Base):
    __tablename__ = 'recordings'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    inspection_id: Mapped[str] = mapped_column(ForeignKey('inspections.id'), index=True)
    followup_id: Mapped[str | None] = mapped_column(ForeignKey('followups.id'))
    file_key: Mapped[str] = mapped_column(String(255))
    original_filename: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[InspectionStatus] = mapped_column(Enum(InspectionStatus))
    attempts: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    media_metadata: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    legacy: Mapped[dict | None] = mapped_column(JSON, deferred=True)


class TaskAnswer(Base):
    __tablename__ = 'task_answers'
    inspection_id: Mapped[str] = mapped_column(ForeignKey('inspections.id'), primary_key=True)
    task_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[dict] = mapped_column(JSON)
