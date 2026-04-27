import os
import subprocess
from pathlib import Path


def download_video_and_audio(url: str, output_dir: Path) -> dict:
    """
    下载 YouTube 视频（mp4）和音频（m4a）。
    返回 {"video": Path, "audio": Path, "title": str, "channel": str}
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    video_path = output_dir / "video.mp4"
    audio_path = output_dir / "audio.m4a"
    info_path = output_dir / "info.json"

    # 1. 下载视频（限制 1080p 以下 mp4，控制文件大小）
    if not video_path.exists():
        cmd_video = [
            "yt-dlp",
            "-f", "best[height<=1080][ext=mp4]/best[height<=1080]",
            "--merge-output-format", "mp4",
            "-o", str(video_path).replace(".mp4", ".%(ext)s"),
            "--write-info-json",
            "--print-json",
            url,
        ]
        subprocess.run(cmd_video, check=True, capture_output=True, text=True)

    # 2. 下载最佳音频（m4a，无需 ffmpeg）
    if not audio_path.exists():
        cmd_audio = [
            "yt-dlp",
            "-f", "bestaudio[ext=m4a]/bestaudio",
            "-o", str(audio_path).replace(".m4a", ".%(ext)s"),
            url,
        ]
        subprocess.run(cmd_audio, check=True, capture_output=True, text=True)

    # 3. 提取元数据（标题、频道）
    title = "未知标题"
    channel = "未知频道"
    if info_path.exists():
        import json
        with open(info_path, "r", encoding="utf-8") as f:
            info = json.load(f)
        title = info.get("title", title)
        channel = info.get("channel", channel)
    else:
        # 备用：用 yt-dlp --print 提取
        cmd = ["yt-dlp", "--print", "%(title)s", "--print", "%(channel)s", url]
        result = subprocess.run(cmd, capture_output=True, text=True)
        lines = result.stdout.strip().split("\n")
        if len(lines) >= 2:
            title, channel = lines[0], lines[1]

    return {
        "video": video_path,
        "audio": audio_path,
        "title": title,
        "channel": channel,
    }
