class UnknownInspection(ValueError):
    pass


class InspectionBusy(RuntimeError):
    pass


class InvalidRecording(ValueError):
    """Permanent input error."""


class EmptyRecording(InvalidRecording):
    pass


class RecordingTooLarge(InvalidRecording):
    pass


class ChecklistNotReady(ValueError):
    def __init__(self, status):
        self.status = status
        super().__init__('Чек-лист ещё не сформирован')


class DocumentationNotReady(RuntimeError):
    pass


class DocumentationUnavailable(RuntimeError):
    pass
