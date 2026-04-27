import os
from pathlib import Path

from openai import OpenAI


class KimiClient:
    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.getenv("MOONSHOT_API_KEY")
        if not self.api_key:
            raise ValueError("MOONSHOT_API_KEY not set")
        self.client = OpenAI(
            api_key=self.api_key,
            base_url="https://api.moonshot.cn/v1",
        )

    def upload_video(self, video_path: Path) -> str:
        """
        上传视频到 Moonshot，返回 file_id。
        """
        video_path = Path(video_path)
        if not video_path.exists():
            raise FileNotFoundError(f"Video file not found: {video_path}")

        file_object = self.client.files.create(
            file=video_path,
            purpose="video",
        )
        return file_object.id

    def analyze_video(self, file_id: str, prompt: str, model: str = "kimi-k2.6") -> str:
        """
        使用 Kimi k2.6 视觉模型分析视频。
        """
        completion = self.client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "你是 Kimi，由 Moonshot AI 提供的人工智能助手，你更擅长中文和英文的对话。你会为用户提供安全，有帮助，准确的回答。",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "video_url",
                            "video_url": {"url": f"ms://{file_id}"},
                        },
                        {"type": "text", "text": prompt},
                    ],
                },
            ],
        )
        return completion.choices[0].message.content
