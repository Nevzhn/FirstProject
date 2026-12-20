"""Pure selection rules; no files, models or network calls."""
import math
import re
from dataclasses import dataclass


def normalize_word(value: str) -> str:
    return ' '.join(re.findall(r'[^\W_]+', value.casefold().replace('ё', 'е')))


@dataclass(frozen=True)
class FrameSelection:
    timestamps: list[float]
    events: list[dict]
    limited: bool = False
    words_available: bool = True
    max_frames: int = 120


@dataclass(frozen=True)
class KeywordFramePolicy:
    keywords: tuple[str, ...]
    radius_seconds: int = 3
    max_frames: int = 120

    def __post_init__(self):
        if not 0 <= self.radius_seconds <= 30 or not 1 <= self.max_frames <= 120:
            raise ValueError('Окно должно быть от 0 до 30 секунд, лимит кадров — от 1 до 120')
        if any(len(normalize_word(word).split()) != 1 for word in self.keywords):
            raise ValueError('Ключевые слова задаются отдельными словами')

    def select(self, transcription: dict | None, duration: float) -> FrameSelection:
        words = transcription.get('words') if transcription else None
        if words is None:
            return FrameSelection([], [], words_available=False, max_frames=self.max_frames)
        keywords = {normalize_word(word) for word in self.keywords}
        events, candidates = [], set()
        for word in words:
            keyword = normalize_word(word['text'])
            if keyword not in keywords:
                continue
            start, end = word['start_seconds'], word['end_seconds']
            if start >= duration or end <= 0:
                continue
            # Use word boundaries, not the beginning of the entire utterance.
            left = max(0, start - self.radius_seconds)
            right = min(duration, end + self.radius_seconds)
            timestamps = [float(t) for t in range(math.ceil(left), math.floor(right) + 1) if t < duration]
            candidates.update(timestamps)
            events.append({'keyword': keyword, 'word': word['text'], 'start_seconds': start,
                           'end_seconds': end, 'window_start_seconds': left,
                           'window_end_seconds': right})
        timestamps = sorted(candidates)
        limited = len(timestamps) > self.max_frames
        if limited:
            # Spread the budget across the recording rather than discard all later events.
            count = self.max_frames
            timestamps = [timestamps[round(i * (len(timestamps) - 1) / (count - 1))] for i in range(count)] if count > 1 else timestamps[:1]
        for event in events:
            event['frame_timestamps'] = [t for t in timestamps if event['window_start_seconds'] <= t <= event['window_end_seconds']]
        return FrameSelection(timestamps, events, limited, max_frames=self.max_frames)
