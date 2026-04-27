import os
from pathlib import Path

import requests


class GroqClient:
    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        if not self.api_key:
            raise ValueError("GROQ_API_KEY not set")
        self.base_url = "https://api.groq.com/openai/v1"

    def transcribe(self, audio_path: Path, model: str = "whisper-large-v3") -> str:
        """
        使用 Groq Whisper API 转录音频为文本。
        返回完整的转录文本。
        """
        audio_path = Path(audio_path)
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        with open(audio_path, "rb") as f:
            files = {"file": (audio_path.name, f, "audio/mpeg")}
            data = {"model": model, "response_format": "text"}
            resp = requests.post(
                f"{self.base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files=files,
                data=data,
                timeout=300,
            )

        if resp.status_code != 200:
            raise RuntimeError(f"Groq Whisper error {resp.status_code}: {resp.text}")

        return resp.text.strip()

    def transcribe_with_segments(self, audio_path: Path, model: str = "whisper-large-v3") -> list:
        """
        使用 Groq Whisper API 转录音频，返回带时间戳的句子级分段。
        返回列表，每项为 {"text": str, "start": float, "end": float}
        """
        audio_path = Path(audio_path)
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        with open(audio_path, "rb") as f:
            files = {"file": (audio_path.name, f, "audio/mpeg")}
            data = {
                "model": model,
                "response_format": "verbose_json",
                "timestamp_granularities[]": "segment",
            }
            resp = requests.post(
                f"{self.base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files=files,
                data=data,
                timeout=300,
            )

        if resp.status_code != 200:
            raise RuntimeError(f"Groq Whisper error {resp.status_code}: {resp.text}")

        result = resp.json()
        segments = result.get("segments", [])
        return [
            {"text": seg["text"].strip(), "start": seg["start"], "end": seg["end"]}
            for seg in segments
        ]
