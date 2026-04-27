import os
import re
import json
import time
import shutil
import subprocess
import glob
from pathlib import Path

from src.clients.minimax_client import MinimaxClient
from src.clients.feishu_client import FeishuClient
from src.utils.protocol import read_markdown


TEMP_DIR = Path(__file__).parent.parent.parent / "temp"
VOICE_CLONES_DIR = Path(__file__).parent.parent.parent / "voice_clones"
PRESETS_PATH = Path(__file__).parent.parent / "data" / "voice_presets.json"
GLOBAL_VOICE_PATH = Path(__file__).parent.parent / "data" / "voice_global.json"


def find_ffmpeg() -> str | None:
    """查找 ffmpeg 可执行文件路径。"""
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path:
        return ffmpeg_path

    env_path = os.getenv("FFMPEG_PATH")
    if env_path and Path(env_path).exists():
        return env_path

    common_paths = [
        r"D:\ffmpeg-*\bin\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    ]
    for pattern in common_paths:
        for path in glob.glob(pattern):
            if Path(path).exists():
                return path

    return None


def extract_final_script(text: str) -> str:
    """从审核输出中提取【最终稿】部分。"""
    marker = "【最终稿】"
    idx = text.find(marker)
    if idx != -1:
        return text[idx + len(marker):].strip()
    parts = text.split("---")
    if len(parts) >= 3:
        return parts[-1].strip()
    return text.strip()


def clean_script_for_tts(text: str) -> str:
    """清理脚本中的非朗读内容，保留 MiniMax 支持的语气标记。"""
    # 1. 移除 Markdown 格式标记 ** ** 和 * *
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)

    # 2. 移除画面提示 【画面：...】
    text = re.sub(r"【画面：.*?】", "", text)

    # 3. 移除章节标记（如 【Chapter 1】、Chapter 1: 等）
    text = re.sub(r"【Chapter\s*\d+.*?】", "", text)
    text = re.sub(r"^Chapter\s*\d+[\s:：].*?$", "", text, flags=re.MULTILINE)

    # 4. 移除填空占位符 ____ 和 ...（三个及以上连续点）
    text = re.sub(r"_{2,}", "", text)
    text = re.sub(r"\.{3,}", "", text)

    # 5. 移除音效描述和拟声词（不朗读的内容）
    # 英文常见音效
    sound_effects = [
        r"\(Ding\)", r"\(Cha-ching\)", r"\(ding\)", r"\(cha-ching\)",
        r"\(swoosh\)", r"\(pop\)", r"\(beep\)", r"\(buzz\)",
        r"\bDing!?\b", r"\bCha-ching!?\b",
        # 中文常见音效
        r"（叮）", r"（铛）", r"（叮咚）", r"（哔）", r"（嗡）",
    ]
    for pattern in sound_effects:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)

    # 6. 移除 URL 链接（TTS 不需要念网址）
    text = re.sub(r"https?://\S+", "", text)

    # 7. 移除多余空行（保留单空行作为段落分隔）
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def load_presets() -> list:
    """加载预设音色列表。"""
    if not PRESETS_PATH.exists():
        return []
    data = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
    return data.get("english", [])


def load_global_voice() -> dict | None:
    """加载全局音色配置。"""
    if not GLOBAL_VOICE_PATH.exists():
        return None
    data = json.loads(GLOBAL_VOICE_PATH.read_text(encoding="utf-8"))
    return data if data.get("voice_id") else None


def save_global_voice(config: dict):
    """保存全局音色配置。"""
    GLOBAL_VOICE_PATH.write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def scan_voice_clones() -> list:
    """扫描 voice_clones 目录下的音频文件。"""
    if not VOICE_CLONES_DIR.exists():
        return []
    files = []
    for ext in ("*.mp3", "*.m4a", "*.wav"):
        files.extend(VOICE_CLONES_DIR.glob(ext))
    return sorted(files)


def select_preset_voice() -> dict:
    """交互式选择预设音色。"""
    presets = load_presets()
    if not presets:
        raise RuntimeError("预设音色列表为空")

    print("\n=== 预设英文音色列表 ===")
    for i, p in enumerate(presets, 1):
        print(f"  {i:2d}. {p['name']}")

    while True:
        choice = input(f"\n请选择音色编号 (1-{len(presets)}): ").strip()
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(presets):
                selected = presets[idx - 1]
                print(f"已选择: {selected['name']} ({selected['voice_id']})")
                return {
                    "mode": "preset",
                    "voice_id": selected["voice_id"],
                    "name": selected["name"],
                }
        print("无效编号，请重新输入")


def sanitize_voice_id(raw: str) -> str:
    """将文件名转换为符合 MiniMax 要求的 voice_id。

    规则：8-256字符，英文字母开头，只能含字母/数字/-/_.
    """
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "", raw)
    cleaned = re.sub(r"^[^a-zA-Z]+", "", cleaned)
    cleaned = cleaned.rstrip("_-")

    if len(cleaned) < 8:
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        cleaned = f"voice{cleaned}-{timestamp}"[:50]

    return cleaned[:256]


def select_cloned_voice(minimax: MinimaxClient) -> dict:
    """从 voice_clones 目录选择音频并克隆。"""
    files = scan_voice_clones()
    if not files:
        print(f"\n[voice_clones] 目录为空: {VOICE_CLONES_DIR}")
        print("请将音频文件（mp3/m4a/wav，10秒-5分钟）放入该目录后重试。")
        raise RuntimeError("没有找到可克隆的音频文件")

    print(f"\n=== voice_clones 目录中的音频文件 ===")
    for i, f in enumerate(files, 1):
        size_mb = f.stat().st_size / (1024 * 1024)
        print(f"  {i:2d}. {f.name} ({size_mb:.1f} MB)")

    while True:
        choice = input(f"\n请选择要克隆的音频编号 (1-{len(files)}): ").strip()
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(files):
                selected_file = files[idx - 1]
                break
        print("无效编号，请重新输入")

    raw_name = selected_file.stem
    voice_id = sanitize_voice_id(raw_name)
    print(f"\n[audio] 原始文件名: '{raw_name}' → 合规 voice_id: '{voice_id}'")
    print(f"\n[audio] 将使用文件名作为 voice_id: {voice_id}")

    has_prompt = input("是否需要上传示例音频以增强克隆效果？(y/N): ").strip().lower()
    prompt_file_id = None
    if has_prompt == "y":
        prompt_files = scan_voice_clones()
        print(f"\n=== 选择示例音频（小于8秒）===")
        for i, f in enumerate(prompt_files, 1):
            print(f"  {i:2d}. {f.name}")
        while True:
            p_choice = input(f"请选择示例音频编号 (1-{len(prompt_files)}): ").strip()
            if p_choice.isdigit():
                p_idx = int(p_choice)
                if 1 <= p_idx <= len(prompt_files):
                    prompt_file = prompt_files[p_idx - 1]
                    print(f"[audio] 正在上传示例音频...")
                    prompt_file_id = minimax.upload_prompt_audio(prompt_file)
                    print(f"[audio] 示例音频上传成功")
                    break
            print("无效编号")

    print(f"[audio] 正在上传复刻音频: {selected_file.name}...")
    file_id = minimax.upload_voice_clone_audio(selected_file)
    print(f"[audio] 复刻音频上传成功，file_id: {file_id}")

    print(f"[audio] 正在克隆音色，voice_id: {voice_id}...")
    sample_text = "Hello, this is a test of the cloned voice."
    result = minimax.clone_voice(
        file_id=file_id,
        voice_id=voice_id,
        prompt_file_id=prompt_file_id,
        sample_text=sample_text,
    )

    returned_voice_id = result.get("voice_id", voice_id)
    print(f"[audio] 音色克隆成功，voice_id: {returned_voice_id}")

    return {
        "mode": "clone",
        "voice_id": returned_voice_id,
        "name": selected_file.name,
        "source": str(selected_file.relative_to(VOICE_CLONES_DIR.parent)),
    }


def get_voice_config(minimax: MinimaxClient) -> dict:
    """获取音色配置，优先全局配置，否则交互式选择。"""
    global_config = load_global_voice()
    if global_config:
        print(f"[audio] 使用全局音色配置: {global_config['name']} ({global_config['voice_id']})")
        return global_config

    print("\n=== 音色配置 ===")
    print("1. 从预设音色列表中选择")
    print("2. 从 voice_clones 目录克隆自定义音色")

    while True:
        choice = input("\n请选择模式 (1/2): ").strip()
        if choice == "1":
            config = select_preset_voice()
            break
        elif choice == "2":
            config = select_cloned_voice(minimax)
            break
        print("无效选项")

    save_global_voice(config)
    print(f"[audio] 音色配置已保存到全局: {GLOBAL_VOICE_PATH}")
    return config


def _poll_async_task(minimax: MinimaxClient, task_id: str, timeout: int = 600) -> str:
    """轮询异步任务直到完成，返回 file_id。"""
    start = time.time()
    while time.time() - start < timeout:
        result = minimax.query_async_task(task_id)
        status = result.get("status", "")
        print(f"[audio] 任务状态: {status}")

        if status.upper() == "SUCCESS":
            file_id = result.get("file_id")
            if file_id:
                return file_id
            raise RuntimeError("任务成功但未返回 file_id")
        elif status.upper() in ("FAILED", "FAIL"):
            raise RuntimeError(f"异步合成失败: {result}")

        time.sleep(5)

    raise RuntimeError(f"轮询超时（{timeout}秒），任务仍未完成")


def audio(topic_id: str) -> Path:
    """
    音频生成节点：将最终稿转换为语音。

    使用 MiniMax 异步长文本 TTS（t2a_async_v2），支持 5 万字符和情感标记。
    输出到 temp/{topic_id}/audio/final.mp3。
    """
    work_dir = TEMP_DIR / topic_id
    draft_03_path = work_dir / "06_draft_03.md"
    audio_dir = work_dir / "audio"
    audio_dir.mkdir(exist_ok=True)
    output_path = audio_dir / "final.mp3"

    if not draft_03_path.exists():
        raise FileNotFoundError(f"终稿不存在: {draft_03_path}")

    # 检查是否已有音频
    if output_path.exists():
        print(f"[audio] 使用已有音频: {output_path}")
        return output_path

    minimax = MinimaxClient()

    # 获取音色配置
    voice_config = get_voice_config(minimax)
    voice_id = voice_config["voice_id"]

    _, draft_03_body = read_markdown(draft_03_path)
    script_text = extract_final_script(draft_03_body)

    # 清理脚本中的非朗读内容
    script_text = clean_script_for_tts(script_text)

    print(f"[audio] 清理后文本共 {len(script_text)} 字符")

    # 异步合成
    print(f"[audio] 正在提交异步合成任务...")
    result = minimax.synthesize_async(
        text=script_text,
        voice_id=voice_id,
        model="speech-2.8-hd",
        speed=1.0,
    )
    task_id = result.get("task_id")
    if not task_id:
        raise RuntimeError(f"创建异步任务失败: {result}")

    print(f"[audio] 任务已提交，task_id: {task_id}")
    print(f"[audio] 开始轮询任务状态（预计 1-3 分钟）...")

    file_id = _poll_async_task(minimax, task_id)
    print(f"[audio] 合成完成，file_id: {file_id}")

    print(f"[audio] 正在下载音频...")
    minimax.download_audio(file_id, str(output_path))
    print(f"[audio] 音频已保存: {output_path}")

    return output_path


if __name__ == "__main__":
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "pilbRRboHAQ_001"
    result = audio(tid)
    print(f"\n完成: {result}")
