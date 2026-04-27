import os

from openai import OpenAI


class YunwuClient:
    def __init__(self, api_key: str = None, base_url: str = None):
        self.api_key = api_key or os.getenv("YUNWU_API_KEY")
        self.base_url = base_url or os.getenv("YUNWU_BASE_URL", "https://yunwu.ai/v1")
        if not self.api_key:
            raise ValueError("YUNWU_API_KEY not set")
        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
        )

    def chat(self, messages: list, model: str = None) -> str:
        """调用云雾 Claude 进行对话。"""
        model = model or os.getenv("YUNWU_MODEL", "claude-sonnet-4-6")
        completion = self.client.chat.completions.create(
            model=model,
            messages=messages,
        )
        return completion.choices[0].message.content
