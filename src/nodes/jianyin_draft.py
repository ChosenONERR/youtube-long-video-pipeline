import os
import re
from pathlib import Path
from difflib import SequenceMatcher

from src.clients.groq_client import GroqClient
from src.utils.protocol import read_markdown

# pyJianYingDraft 动态导入（未安装时不报错）
try:
    import pyJianYingDraft as draft
    from pyJianYingDraft import TrackType, trange
    _HAS_JY = True
except ImportError:
    _HAS_JY = False

TEMP_DIR = Path(__file__).parent.parent.parent / "temp"

# 默认剪映草稿目录（Windows）
DEFAULT_JY_DRAFT_DIR = Path(
    os.getenv("JIANYING_DRAFT_DIR")
    or r"C:\Users\55496\AppData\Local\JianyingPro\User Data\Projects\com.lveditor.draft"
)


def normalize(text: str) -> str:
    """标准化文本用于模糊匹配：去标点、小写、合并空格。"""
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _greedy_match(scenes: list, segments: list) -> list:
    """贪婪顺序匹配：每个画面在剩余 segments 中找最佳匹配窗口。"""
    matched = []
    seg_cursor = 0

    for scene in scenes:
        scene_norm = normalize(scene["script"])
        scene_words = scene_norm.split()

        best_sim = 0
        best_start = None
        best_end = None

        for start_offset in range(seg_cursor, min(seg_cursor + 20, len(segments))):
            combined_words = []
            for j in range(start_offset, min(start_offset + 25, len(segments))):
                seg_text = normalize(segments[j]["text"])
                combined_words.extend(seg_text.split())
                combined_text = " ".join(combined_words)

                if len(combined_words) > len(scene_words) * 2 + 15:
                    break

                sim = SequenceMatcher(None, scene_norm, combined_text).ratio()
                if sim > best_sim:
                    best_sim = sim
                    best_start = start_offset
                    best_end = j
                    seg_cursor = j + 1

        if best_start is not None:
            matched.append({
                "index": scene["index"],
                "script": scene["script"],
                "start_seg": best_start,
                "end_seg": best_end,
                "start_time": segments[best_start]["start"],
                "end_time": segments[best_end]["end"],
                "similarity": round(best_sim, 3),
            })
        else:
            matched.append({
                "index": scene["index"],
                "script": scene["script"],
                "start_seg": None,
                "end_seg": None,
                "start_time": None,
                "end_time": None,
                "similarity": 0,
            })

    return matched


def _fix_boundary_overlap(scenes: list, segments: list, matched: list) -> list:
    """
    修正相邻画面之间的边界重叠。
    核心问题：贪婪匹配可能把画面 N+1 的第一句话"抢"给画面 N。
    修正逻辑：检查画面 N 的最后一个 segment，如果它和画面 N+1 的脚本开头高度匹配，
    就把它移给画面 N+1。
    """
    for i in range(len(matched) - 1):
        curr = matched[i]
        nxt = matched[i + 1]

        if curr["end_seg"] is None or nxt["start_seg"] is None:
            continue

        # 检查画面 N 的最后一个 segment
        last_seg_idx = curr["end_seg"]
        last_seg_text = normalize(segments[last_seg_idx]["text"])

        # 画面 N+1 的脚本开头（前 15 个词）
        nxt_script_norm = normalize(nxt["script"])
        nxt_start_words = " ".join(nxt_script_norm.split()[:15])

        # 如果最后一个 segment 和下一个画面开头匹配度高，说明它属于下一个画面
        sim = SequenceMatcher(None, nxt_start_words, last_seg_text).ratio()
        if sim > 0.7:
            # 把最后一个 segment 移给下一个画面
            curr["end_seg"] -= 1
            if curr["end_seg"] < curr["start_seg"]:
                # 极端情况：当前画面只剩一个 segment 也被移走了
                curr["end_seg"] = curr["start_seg"]
            else:
                curr["end_time"] = segments[curr["end_seg"]]["end"]
                nxt["start_seg"] = last_seg_idx
                nxt["start_time"] = segments[last_seg_idx]["start"]

    # 重新计算时长和相似度
    for m in matched:
        if m["start_seg"] is not None:
            m["duration"] = round(m["end_time"] - m["start_time"], 2)
            # 重新计算相似度
            combined = " ".join(
                normalize(segments[j]["text"])
                for j in range(m["start_seg"], m["end_seg"] + 1)
            )
            m["similarity"] = round(
                SequenceMatcher(None, normalize(m["script"]), combined).ratio(), 3
            )
        else:
            m["duration"] = None

    return matched


def match_scenes_to_segments(scenes: list, segments: list) -> list:
    """完整的场景-音频分段匹配：贪婪匹配 + 边界重叠修正。"""
    matched = _greedy_match(scenes, segments)
    matched = _fix_boundary_overlap(scenes, segments, matched)
    return matched


def _parse_scenes(topic_id: str) -> list:
    """从场景分析文档解析画面列表。"""
    analysis_path = TEMP_DIR / topic_id / "07a_scene_analysis.md"
    if not analysis_path.exists():
        raise FileNotFoundError(f"场景分析不存在: {analysis_path}")

    _, body = read_markdown(analysis_path)
    scenes = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("|") or line.startswith("|-") or line.startswith("| 画面"):
            continue
        parts = [p.strip() for p in line.split("|")[1:-1]]
        if len(parts) >= 2:
            try:
                scenes.append({"index": int(parts[0]), "script": parts[1]})
            except ValueError:
                continue
    return scenes


def generate_jianyin_draft(topic_id: str, draft_name: str = None) -> Path:
    """
    生成剪映草稿：把图片和音频按画面精确对齐。

    参数:
        topic_id: 选题 ID
        draft_name: 草稿名称（默认使用 topic_id）
    """
    if not _HAS_JY:
        raise RuntimeError("pyJianYingDraft 未安装，请先运行: pip install pyJianYingDraft")

    work_dir = TEMP_DIR / topic_id
    pics_dir = work_dir / "visuals" / "pics"
    audio_path = work_dir / "audio" / "final.mp3"

    if not audio_path.exists():
        raise FileNotFoundError(f"音频不存在: {audio_path}")

    draft_name = draft_name or topic_id

    # 1. 读取画面
    scenes = _parse_scenes(topic_id)
    if not scenes:
        raise RuntimeError("未能解析出任何画面")
    print(f"[jianyin_draft] 共 {len(scenes)} 个画面")

    # 2. Whisper 转写获取时间戳
    print(f"[jianyin_draft] 正在调用 Whisper 分析音频...")
    groq = GroqClient()
    segments = groq.transcribe_with_segments(audio_path)
    print(f"[jianyin_draft] Whisper 返回 {len(segments)} 个句子级分段")

    # 3. 匹配画面和音频分段
    print(f"[jianyin_draft] 正在匹配画面与音频时间戳...")
    matched = match_scenes_to_segments(scenes, segments)

    matched_count = sum(1 for m in matched if m["similarity"] >= 0.5)
    print(f"[jianyin_draft] 匹配完成: {matched_count}/{len(scenes)} 个画面成功匹配")

    # 4. 创建剪映草稿
    print(f"[jianyin_draft] 正在创建剪映草稿: {draft_name}")
    draft_folder = draft.DraftFolder(str(DEFAULT_JY_DRAFT_DIR))
    script = draft_folder.create_draft(
        draft_name,
        width=1920,
        height=1080,
        fps=30,
        allow_replace=True,
    )

    # 添加轨道
    script.add_track(TrackType.video)
    script.add_track(TrackType.audio)

    # 5. 遍历画面，添加图片和音频
    current_time_us = 0  # 当前时间轴位置（微秒）
    added_pics = 0
    skipped_pics = 0

    for m in matched:
        scene_idx = m["index"]
        duration_s = m.get("duration")

        if duration_s is None or duration_s <= 0:
            print(f"[jianyin_draft] 警告: 画面 {scene_idx} 无有效时长，跳过")
            skipped_pics += 1
            continue

        # 图片路径
        pic_path = pics_dir / f"{scene_idx}-1.png"
        if not pic_path.exists():
            print(f"[jianyin_draft] 警告: 图片不存在，跳过画面 {scene_idx}: {pic_path}")
            skipped_pics += 1
            continue

        # 添加图片到视频轨道
        pic_seg = draft.VideoSegment(
            str(pic_path),
            trange(f"{current_time_us / 1_000_000}s", f"{duration_s}s"),
        )
        script.add_segment(pic_seg)
        added_pics += 1

        current_time_us += int(duration_s * 1_000_000)

    # 6. 添加完整音频到音轨
    if audio_path.exists():
        total_duration_s = current_time_us / 1_000_000
        audio_seg = draft.AudioSegment(
            str(audio_path),
            trange("0s", f"{total_duration_s}s"),
        )
        script.add_segment(audio_seg)

    # 7. 保存草稿
    script.save()
    draft_path = DEFAULT_JY_DRAFT_DIR / draft_name
    print(f"[jianyin_draft] 草稿已保存: {draft_path}")
    print(f"[jianyin_draft] 添加图片: {added_pics} 张, 跳过: {skipped_pics} 张")

    return draft_path


def jianyin_draft(topic_id: str, draft_name: str = None) -> dict:
    """对外接口，返回结构化结果。"""
    draft_path = generate_jianyin_draft(topic_id, draft_name)
    return {
        "status": "completed",
        "draft_path": str(draft_path),
    }


if __name__ == "__main__":
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "pilbRRboHAQ_001"
    result = jianyin_draft(tid)
    print(f"\n完成: {result}")
