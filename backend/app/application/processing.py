from collections.abc import Callable

from app.application.ports import MediaPreparer, SpeechRecognizer, FrameAnalyzer, UnitOfWorkFactory
from app.domain.event_observations import event_context, summarize_event, event_kind
from app.domain.frame_selection import KeywordFramePolicy
from app.domain.errors import InvalidRecording, UnknownInspection
from app.domain.inspection import InspectionStatus, ProcessingResult

MAX_ATTEMPTS = 3


class AnalyzeRecording:
    def __init__(self, media: MediaPreparer, speech: SpeechRecognizer, vision: FrameAnalyzer, selection: KeywordFramePolicy | None = None):
        self.media = media
        self.speech = speech
        self.vision = vision
        self.selection = selection

    def __call__(self, file_key: str, report=lambda *args: None) -> ProcessingResult:
        prepared = self.media.prepare(file_key)
        audio_key = prepared.metadata['audio_file_key']
        if audio_key:
            report('transcribing')
        transcription = self.speech.transcribe(audio_key) if audio_key else None
        if self.selection is not None and prepared.metadata.get('has_video'):
            report('selecting_frames')
            plan = self.selection.select(transcription, prepared.duration_seconds)
            prepared = self.media.select_frames(file_key, prepared, plan)
        events = prepared.metadata.get('keyword_events', [])
        contexts = [event_context(event, transcription, index) for index, event in enumerate(events)]
        frames = {frame['requested_timestamp_seconds']: frame for frame in prepared.metadata['frames']}
        event_times = {t for context in contexts for t in context['frame_timestamps']}
        # Generic descriptions are only for overview frames outside any event.
        overview = [(t, frame) for t, frame in frames.items() if t not in event_times]
        # Count timestamps once, including frames shared by several event windows.
        remaining = {t: 1 for t, _ in overview}
        for context in contexts:
            if event_kind(context['keyword']) != 'audio':
                for t in context['frame_timestamps']:
                    if t in frames:
                        remaining[t] = remaining.get(t, 0) + 1
        total = len(remaining)

        def finished(t):
            remaining[t] -= 1
            if remaining[t] == 0:
                del remaining[t]
                report('analyzing_frames', total - len(remaining), total)

        if total:
            report('analyzing_frames', 0, total)
        observations = []
        for t, frame in overview:
            observations.append(self.vision.describe(frame['file_key'], t))
            finished(t)
        event_observations = []
        for context in contexts:
            assessments = []
            for t in context['frame_timestamps']:
                if t in frames and event_kind(context['keyword']) != 'audio':
                    assessments.append(self.vision.evaluate(frames[t]['file_key'], t, context))
                    finished(t)
            event_observations.append(summarize_event(context, assessments))
        return ProcessingResult(
            text='ДЕМОНСТРАЦИОННЫЙ ЧЕК-ЛИСТ. Аудио и кадры подготовлены. '
                 'Описания кадров сохранены отдельно. Сопоставление с документацией ещё не подключено.',
            duration_seconds=prepared.duration_seconds,
            media_metadata=prepared.metadata,
            transcription=transcription,
            visual_observations=observations,
            event_observations=event_observations,
        )


class ProcessInspection:
    def __init__(self, uow: UnitOfWorkFactory, analyze: Callable[..., ProcessingResult], checklist_builder=None):
        self.uow = uow
        self.analyze = analyze
        self.checklist_builder = checklist_builder

    def __call__(self, inspection_id: str) -> None:
        with self.uow(inspection_id) as uow:
            inspection = uow.inspections.get(inspection_id)
            if inspection is None:
                raise UnknownInspection('Испытание не найдено')
            if inspection.terminal:
                return
            if not inspection.start(MAX_ATTEMPTS):
                uow.inspections.save(inspection)
                uow.enqueue(inspection_id, failed=True)
                uow.commit()
                return
            uow.inspections.save(inspection)
            uow.commit()

            def report(stage, done=None, total=None):
                inspection.processing_stage = stage
                if done is not None:
                    inspection.processed_frames, inspection.total_frames = done, total
                uow.inspections.progress(inspection)
                uow.commit()

            try:
                result = self.analyze(inspection.file_key, report=report)
                if self.checklist_builder is not None:
                    result = self.checklist_builder(result, inspection.documentation_profile, report=report)
            except Exception as exc:
                inspection.fail(str(exc), MAX_ATTEMPTS, permanent=isinstance(exc, InvalidRecording))
                uow.inspections.save(inspection)
                uow.enqueue(inspection_id, failed=inspection.status == InspectionStatus.FAILED)
                uow.commit()
                return
            inspection.complete(result)
            uow.inspections.save(inspection)
            uow.inspections.save_checklist(inspection_id, result.text, result.checklist_data)
            uow.commit()
