import os
import time
import base64
import requests
from pathlib import Path


class MinimaxClient:
    """MiniMax TTS 与音色克隆客户端（支持异步长文本合成）。"""

    BASE_URL = "https://api.minimaxi.com/v1"

    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.getenv("MINIMAX_API_KEY")
        if not self.api_key:
            raise ValueError("MINIMAX_API_KEY not set")
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
        }

    def _decode_audio(self, audio_data: str) -> bytes:
        """尝试 hex 或 base64 解码音频数据。"""
        try:
            return bytes.fromhex(audio_data)
        except ValueError:
            pass
        try:
            return base64.b64decode(audio_data)
        except Exception:
            pass
        raise ValueError("无法解码音频数据（非 hex 也非 base64）")

    def upload_voice_clone_audio(self, audio_path: Path | str) -> str:
        """上传待克隆的音频文件，返回 file_id。"""
        audio_path = Path(audio_path)
        if not audio_path.exists():
            raise FileNotFoundError(f"音频文件不存在: {audio_path}")

        url = f"{self.BASE_URL}/files/upload"
        with open(audio_path, "rb") as f:
            files = {"file": (audio_path.name, f)}
            data = {"purpose": "voice_clone"}
            resp = requests.post(url, headers=self.headers, data=data, files=files, timeout=60)
        resp.raise_for_status()
        result = resp.json()
        return result["file"]["file_id"]

    def upload_prompt_audio(self, audio_path: Path | str) -> str:
        """上传示例音频（增强克隆效果），返回 file_id。"""
        audio_path = Path(audio_path)
        if not audio_path.exists():
            raise FileNotFoundError(f"音频文件不存在: {audio_path}")

        url = f"{self.BASE_URL}/files/upload"
        with open(audio_path, "rb") as f:
            files = {"file": (audio_path.name, f)}
            data = {"purpose": "prompt_audio"}
            resp = requests.post(url, headers=self.headers, data=data, files=files, timeout=60)
        resp.raise_for_status()
        result = resp.json()
        return result["file"]["file_id"]

    def clone_voice(
        self,
        file_id: str,
        voice_id: str,
        prompt_file_id: str = None,
        prompt_text: str = "",
        sample_text: str = "",
        model: str = "speech-2.8-hd",
    ) -> dict:
        """
        调用快速复刻接口克隆音色。

        Args:
            file_id: 上传复刻音频后返回的 file_id
            voice_id: 自定义音色ID（用户定义，后续TTS使用）
            prompt_file_id: 示例音频 file_id（可选）
            prompt_text: 示例音频对应的文本（可选）
            sample_text: 试听文本（可选）
            model: 克隆模型

        Returns:
            API 返回的完整结果字典
        """
        url = f"{self.BASE_URL}/voice_clone"
        payload = {
            "file_id": file_id,
            "voice_id": voice_id,
            "model": model,
        }
        if sample_text:
            payload["text"] = sample_text
        if prompt_file_id:
            payload["clone_prompt"] = {
                "prompt_audio": prompt_file_id,
            }
            if prompt_text:
                payload["clone_prompt"]["prompt_text"] = prompt_text

        headers = {**self.headers, "Content-Type": "application/json"}
        resp = requests.post(url, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        return resp.json()

    def synthesize_async(
        self,
        text: str,
        voice_id: str,
        model: str = "speech-2.8-hd",
        speed: float = 1.1,
        emotion: str = None,
    ) -> dict:
        """
        创建异步语音合成任务。

        Args:
            text: 待合成文本（最长 5 万字符）
            voice_id: 音色ID
            model: TTS 模型，默认 speech-2.8-hd（支持语气词标签）
            speed: 语速 0.5-2.0，默认 1.1
            emotion: 全局情绪，可选 happy/sad/angry/fearful/disgusted/surprised/calm/fluent/whisper

        Returns:
            API 返回结果字典，含 task_id、file_id 等
        """
        url = f"{self.BASE_URL}/t2a_async_v2"
        voice_setting = {
            "voice_id": voice_id,
            "speed": speed,
            "vol": 1.0,
            "pitch": 0,
        }
        if emotion:
            voice_setting["emotion"] = emotion

        payload = {
            "model": model,
            "text": text,
            "language_boost": "auto",
            "voice_setting": voice_setting,
            "audio_setting": {
                "audio_sample_rate": 32000,
                "bitrate": 128000,
                "format": "mp3",
                "channel": 1,
            },
        }

        headers = {**self.headers, "Content-Type": "application/json"}
        resp = requests.post(url, headers=headers, json=payload, timeout=60)
        resp.raise_for_status()
        return resp.json()

    def query_async_task(self, task_id: str) -> dict:
        """查询异步语音合成任务状态。"""
        url = f"{self.BASE_URL}/query/t2a_async_query_v2"
        params = {"task_id": task_id}
        resp = requests.get(url, headers=self.headers, params=params, timeout=30)
        resp.raise_for_status()
        return resp.json()

    def download_audio(self, file_id: str, output_path: str) -> str:
        """通过 file_id 下载音频文件。"""
        # 先尝试文件检索接口
        url = f"{self.BASE_URL}/files/retrieve"
        params = {"file_id": file_id}
        resp = requests.get(url, headers=self.headers, params=params, timeout=30)

        if resp.status_code == 200:
            data = resp.json()
            download_url = data.get("file", {}).get("download_url")
            if download_url:
                audio_resp = requests.get(download_url, timeout=120)
                audio_resp.raise_for_status()
                with open(output_path, "wb") as f:
                    f.write(audio_resp.content)
                return output_path

        # 备选：直接尝试拼接下载链接
        fallback_url = f"{self.BASE_URL}/files/{file_id}"
        resp2 = requests.get(fallback_url, headers=self.headers, timeout=120)
        if resp2.status_code == 200:
            content_type = resp2.headers.get("Content-Type", "")
            if "json" in content_type:
                data = resp2.json()
                download_url = data.get("file", {}).get("download_url") or data.get("download_url")
                if download_url:
                    audio_resp = requests.get(download_url, timeout=120)
                    audio_resp.raise_for_status()
                    with open(output_path, "wb") as f:
                        f.write(audio_resp.content)
                    return output_path
            else:
                # 直接返回音频内容
                with open(output_path, "wb") as f:
                    f.write(resp2.content)
                return output_path

        raise RuntimeError(f"无法下载音频，file_id: {file_id}")

    def synthesize(
        self,
        text: str,
        voice_id: str,
        model: str = "speech-02-turbo",
        speed: float = 1.0,
        output_path: str = None,
    ) -> str:
        """
        同步语音合成（保留兼容）。

        Args:
            text: 要转换的文本（单次最长约 10000 字符）
            voice_id: 语音ID（预设或克隆）
            model: TTS 模型
            speed: 语速
            output_path: 输出文件路径

        Returns:
            保存的音频文件路径
        """
        url = f"{self.BASE_URL}/t2a_v2"
        payload = {
            "model": model,
            "text": text,
            "stream": False,
            "voice_setting": {
                "voice_id": voice_id,
                "speed": speed,
                "vol": 1.0,
                "pitch": 0,
            },
            "audio_setting": {
                "sample_rate": 32000,
                "bitrate": 128000,
                "format": "mp3",
                "channel": 1,
            },
        }

        headers = {**self.headers, "Content-Type": "application/json"}
        resp = requests.post(url, headers=headers, json=payload, timeout=180)
        resp.raise_for_status()
        data = resp.json()

        if data.get("base_resp", {}).get("status_code") != 0:
            msg = data.get("base_resp", {}).get("status_msg", "unknown error")
            raise RuntimeError(f"MiniMax TTS error: {msg}")

        audio_bytes = self._decode_audio(data["data"]["audio"])

        if output_path:
            with open(output_path, "wb") as f:
                f.write(audio_bytes)
            return output_path

        return audio_bytes
