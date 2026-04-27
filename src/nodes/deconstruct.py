import os
from pathlib import Path
from datetime import datetime

from src.clients.kimi_client import KimiClient
from src.clients.groq_client import GroqClient
from src.clients.feishu_client import FeishuClient
from src.utils.youtube import download_video_and_audio


PROMPTS_DIR = Path(__file__).parent.parent / "prompts"
TEMP_DIR = Path(__file__).parent.parent.parent / "temp"


def load_prompt(name: str, replacements: dict = None) -> str:
    """加载提示词模板，替换占位符。"""
    path = PROMPTS_DIR / f"{name}.txt"
    if not path.exists():
        raise FileNotFoundError(f"Prompt not found: {path}")
    text = path.read_text(encoding="utf-8")
    if replacements:
        for key, val in replacements.items():
            text = text.replace(f"{{{{{key}}}}}", str(val))
    return text


def deconstruct(youtube_url: str, topic_id: str, track: str = None) -> Path:
    """
    拆爆款节点。

    Args:
        youtube_url: YouTube 视频链接
        topic_id: 选题唯一标识（用于本地目录命名）
        track: 赛道名称，如未传入则从飞书 config 表读取

    Returns:
        01_deconstruct.md 文件路径
    """
    # 1. 准备目录
    work_dir = TEMP_DIR / topic_id
    work_dir.mkdir(parents=True, exist_ok=True)

    # 2. 获取赛道（如果未传入，从飞书 config 表读取）
    if not track:
        feishu = FeishuClient()
        track = feishu.get_config("赛道") or "揭秘现代生活陷阱"

    # 3. 下载视频和音频
    print(f"[deconstruct] 下载视频: {youtube_url}")
    meta = download_video_and_audio(youtube_url, work_dir)
    print(f"[deconstruct] 视频: {meta['video']}, 音频: {meta['audio']}")

    # 4. Whisper 转录（提取音频中的脚本）
    transcript_path = work_dir / "transcript.txt"
    if not transcript_path.exists():
        print("[deconstruct] Groq Whisper 转录中...")
        groq = GroqClient()
        transcript = groq.transcribe(meta["audio"])
        transcript_path.write_text(transcript, encoding="utf-8")
        print(f"[deconstruct] 转录完成，保存至 {transcript_path}")
    else:
        transcript = transcript_path.read_text(encoding="utf-8")
        print(f"[deconstruct] 使用已有转录: {transcript_path}")

    # 5. Kimi k2.6 视觉分析
    deconstruct_path = work_dir / "01_deconstruct.md"
    if not deconstruct_path.exists():
        print("[deconstruct] Kimi k2.6 视觉分析中...")
        kimi = KimiClient()
        file_id = kimi.upload_video(meta["video"])
        print(f"[deconstruct] 视频已上传，file_id: {file_id}")

        # 加载提示词
        prompt = load_prompt("deconstruct", {"赛道": track, "视频链接": youtube_url})
        format_prompt = load_prompt("deconstruct_format", {"赛道": track, "视频链接": youtube_url})
        full_prompt = f"{prompt}\n\n{format_prompt}"

        analysis = kimi.analyze_video(file_id, full_prompt)

        # 6. 合并输出（YAML Frontmatter + 分析 + 转录）
        output = f"""---
视频链接: {youtube_url}
视频标题: {meta['title']}
频道名称: {meta['channel']}
赛道: {track}
分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
---

{analysis}

---

# 原视频脚本转录

```
{transcript}
```
"""
        deconstruct_path.write_text(output, encoding="utf-8")
        print(f"[deconstruct] 分析报告保存至 {deconstruct_path}")
    else:
        print(f"[deconstruct] 使用已有分析: {deconstruct_path}")

    return deconstruct_path


if __name__ == "__main__":
    # 本地测试入口
    import sys
    url = sys.argv[1] if len(sys.argv) > 1 else "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    tid = sys.argv[2] if len(sys.argv) > 2 else "test_001"
    result = deconstruct(url, tid)
    print(f"\n完成: {result}")
