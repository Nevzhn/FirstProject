from pathlib import Path

from app.infrastructure.vision import qwen


class QwenFrameAnalyzer:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir

    def describe(self, frame_key: str, timestamp_seconds: float) -> dict:
        result = qwen.describe_frame(self.data_dir / frame_key)
        return {'file_key': frame_key, 'requested_timestamp_seconds': timestamp_seconds, **result}


    def evaluate(self, frame_key: str, timestamp_seconds: float, event: dict) -> dict:
        result = qwen.evaluate_frame(self.data_dir / frame_key, event)
        return {'file_key': frame_key, 'requested_timestamp_seconds': timestamp_seconds, **result}
