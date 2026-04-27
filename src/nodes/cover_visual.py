import os
import re
import csv
import time
import subprocess
from pathlib import Path
from datetime import datetime

from openai import InternalServerError, APITimeoutError, APIConnectionError

from src.clients.kimi_client import KimiClient
from src.clients.feishu_client import FeishuClient
from src.utils.protocol import read_markdown, write_markdown


PROMPTS_DIR = Path(__file__).parent.parent / "prompts"
TEMP_DIR = Path(__file__).parent.parent.parent / "temp"
JIMENG_PIC_SCRIPT = Path(__file__).parent.parent / "external" / "jimeng" / "batch_generate.py"
JIMENG_VIDEO_SCRIPT = Path(__file__).parent.parent / "external" / "jimeng" / "batch_generate_video.py"


def load_prompt(name: str, replacements: dict = None) -> str:
    path = PROMPTS_DIR / f"{name}.txt"
    if not path.exists():
        raise FileNotFoundError(f"Prompt not found: {path}")
    text = path.read_text(encoding="utf-8")
    if replacements:
        for key, val in replacements.items():
            text = text.replace(f"{{{{{key}}}}}", str(val))
    return text


def call_kimi_with_retry(kimi_client, model: str, messages: list, max_retries: int = 3, timeout: float = 300):
    for attempt in range(max_retries + 1):
        try:
            return kimi_client.chat.completions.create(
                model=model,
                messages=messages,
                timeout=timeout,
            )
        except (InternalServerError, APITimeoutError, APIConnectionError) as e:
            if attempt == max_retries:
                raise
            wait = 10 * (attempt + 1)
            print(f"[cover_visual] API 异常（{e.__class__.__name__}），{wait}秒后第 {attempt + 1} 次重试...")
            time.sleep(wait)


def extract_clean_script(text: str) -> str:
    """从 draft_03 提取干净的口播脚本，去掉审核报告、画面标记、markdown、章节标题。"""
    marker = "【最终稿】"
    idx = text.find(marker)
    if idx != -1:
        text = text[idx + len(marker):].strip()

    lines = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # 跳过画面标记
        if line.startswith("【画面"):
            continue
        # 跳过章节标题如 **【Hook】**、**【Chapter 1: xxx】**、**【CTA Outro】**
        if re.match(r"^\*\*?【\s*(Hook|Chapter|CTA)", line):
            continue
        # 去掉分隔线
        if line == "---":
            continue
        # 去掉 markdown 加粗/斜体
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        line = re.sub(r"\*(.+?)\*", r"\1", line)
        lines.append(line)

    return "\n".join(lines)


def calculate_video_duration(script_text: str) -> int:
    """按 160 词/分钟计算视频时长，范围 4-15 秒。"""
    words = len(re.findall(r"[a-zA-Z]+", script_text))
    duration = round(words / 160 * 60)
    return max(4, min(15, duration))


def parse_scenes_from_analysis(text: str) -> list:
    """从场景分析文档解析场景列表（2列表格：编号、脚本）。"""
    scenes = []
    in_table = False

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("| 场景编号") or line.startswith("| 画面编号"):
            in_table = True
            continue
        if in_table and line.startswith("|---"):
            continue
        if in_table and line.startswith("|"):
            parts = [p.strip() for p in line.split("|")[1:-1]]
            if len(parts) >= 2:
                try:
                    scene_idx = int(parts[0])
                    scenes.append({
                        "index": scene_idx,
                        "script": parts[1],
                    })
                except ValueError:
                    continue

    return scenes


def parse_prompts_from_output(text: str) -> list:
    """从 Kimi 提示词输出解析结构化数据（适配无 ### 场景标记的格式）。"""
    results = []
    # 用非贪婪匹配找到每个场景的四个部分
    pattern = re.compile(
        r'\*\*对应脚本：\*\*\s*(.*?)'
        r'\s*\*\*图片Prompt：\*\*\s*(.*?)'
        r'\s*\*\*视频Prompt：\*\*\s*(.*?)'
        r'(?=(?:\s*\*\*对应脚本：\*\*|\s*---|\Z))',
        re.DOTALL,
    )
    for idx, m in enumerate(pattern.finditer(text), start=1):
        script = m.group(1).strip()
        pic_prompt = m.group(2).strip()
        video_prompt = m.group(3).strip()
        # 去掉尾部可能残留的 ---
        video_prompt = re.sub(r'\n?---+\s*$', '', video_prompt).strip()
        if pic_prompt or video_prompt:
            results.append({
                "index": idx,
                "script": script,
                "pic_prompt": pic_prompt,
                "video_prompt": video_prompt,
            })
    return results


def generate_scene_analysis(topic_id: str) -> Path:
    """第一步：生成场景分析文档。"""
    work_dir = TEMP_DIR / topic_id
    draft_03_path = work_dir / "06_draft_03.md"
    output_path = work_dir / "07a_scene_analysis.md"

    _, draft_body = read_markdown(draft_03_path)
    clean_script = extract_clean_script(draft_body)

    print(f"[cover_visual] 脚本共 {len(clean_script)} 字符，正在生成场景分析...")

    prompt = load_prompt("visual_analyze", {
        "脚本内容": clean_script,
    })

    kimi = KimiClient()
    resp = call_kimi_with_retry(
        kimi.client,
        model="kimi-k2.5",
        messages=[
            {"role": "system", "content": "你是一位专业的视频场景分析专家。"},
            {"role": "user", "content": prompt},
        ],
    )
    output_text = resp.choices[0].message.content

    write_markdown(output_path, {
        "选题ID": topic_id,
        "阶段": "场景分析",
        "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }, output_text)

    print(f"[cover_visual] 场景分析已保存: {output_path}")
    return output_path


def generate_visual_prompts(topic_id: str, protagonists: list, scenes: list) -> Path:
    """第二步：分批生成视觉提示词，每批 5 个场景。"""
    work_dir = TEMP_DIR / topic_id
    output_path = work_dir / "07b_visual_prompts.md"

    print(f"[cover_visual] 共 {len(scenes)} 个场景，分批生成提示词（每批 5 个）...")

    feishu = FeishuClient()
    style = feishu.get_config("画面风格") or (
        "2D欧美成人动画风格，粗黑的线条勾勒，纯色，大色块平涂，"
        "清晰如矢量的边缘，无纹理的扁平表面，极简的赛璐璐阴影，现代美漫插画。"
    )

    protagonists_str = ", ".join(protagonists) if protagonists else "无"

    kimi = KimiClient()
    all_outputs = []
    batch_size = 5

    for i in range(0, len(scenes), batch_size):
        batch = scenes[i:i + batch_size]
        batch_text = "\n\n".join([
            f"### 场景 {s['index']}\n对应脚本：{s['script']}"
            for s in batch
        ])

        prompt = load_prompt("visual_generate", {
            "角色列表": protagonists_str,
            "场景列表": batch_text,
        })

        # 非第一批时，追加风格参考示例以确保一致性
        if i > 0 and all_outputs:
            ref = all_outputs[0][:800]
            prompt += f"\n\n【风格参考示例】\n以下是已生成场景的风格，请严格保持一致：\n{ref}"

        print(f"[cover_visual] 正在生成批次 {i // batch_size + 1}/{(len(scenes) - 1) // batch_size + 1}（场景 {batch[0]['index']}-{batch[-1]['index']}）...")
        resp = call_kimi_with_retry(
            kimi.client,
            model="kimi-k2.6",
            messages=[
                {"role": "system", "content": "你是一位专业的 AI 视觉分析与生成专家。"},
                {"role": "user", "content": prompt},
            ],
        )
        output = resp.choices[0].message.content
        all_outputs.append(output)
        time.sleep(1)

    full_output = "\n\n".join(all_outputs)

    write_markdown(output_path, {
        "选题ID": topic_id,
        "阶段": "视觉提示词生成",
        "场景数量": len(scenes),
        "画面风格": style,
        "角色列表": protagonists_str,
        "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }, full_output)

    print(f"[cover_visual] 视觉提示词已保存: {output_path}")
    return output_path


def write_csv_files(topic_id: str, prompts: list) -> tuple[Path, Path]:
    """第三步：生成图片和视频两个 CSV 文件。"""
    work_dir = TEMP_DIR / topic_id
    pic_csv_path = work_dir / "07c_pic_prompts.csv"
    video_csv_path = work_dir / "07c_video_prompts.csv"

    feishu = FeishuClient()
    style = feishu.get_config("画面风格") or (
        "2D欧美成人动画风格，粗黑的线条勾勒，纯色，大色块平涂，"
        "清晰如矢量的边缘，无纹理的扁平表面，极简的赛璐璐阴影，现代美漫插画。"
    )

    # 图片 CSV：序号,文生图提示词,风格提示词
    with open(pic_csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["序号", "文生图提示词", "风格提示词"])
        for p in prompts:
            writer.writerow([p["index"], p["pic_prompt"], style])

    # 视频 CSV：序号,文生视频提示词,图生视频提示词,图生视频参考路径,全能参考提示词,全能参考路径,视频时长
    with open(video_csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["序号", "文生视频提示词", "图生视频提示词", "图生视频参考路径", "全能参考提示词", "全能参考路径", "视频时长"])
        for p in prompts:
            duration = calculate_video_duration(p["script"])
            writer.writerow([p["index"], p["video_prompt"], "", "", "", "", duration])

    print(f"[cover_visual] 图片 CSV: {pic_csv_path}")
    print(f"[cover_visual] 视频 CSV: {video_csv_path}")
    return pic_csv_path, video_csv_path


def batch_generate_images(csv_path: Path, out_dir: Path, indices: str = None):
    """调用 jimeng-cli-auto 批量生图。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "python", str(JIMENG_PIC_SCRIPT),
        "--csv", str(csv_path),
        "--out", str(out_dir),
    ]
    if indices:
        cmd.extend(["--indices", indices])

    print(f"[cover_visual] 启动批量生图...")
    print(f"[cover_visual] 命令: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=False, text=True, encoding="utf-8")
    return result.returncode == 0


def batch_generate_videos(csv_path: Path, out_dir: Path, indices: str = None):
    """调用 jimeng-cli-auto 批量生视频。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "python", str(JIMENG_VIDEO_SCRIPT),
        "--csv", str(csv_path),
        "--out", str(out_dir),
    ]
    if indices:
        cmd.extend(["--indices", indices])

    print(f"[cover_visual] 启动批量生视频...")
    print(f"[cover_visual] 命令: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=False, text=True, encoding="utf-8")
    return result.returncode == 0


def step_analyze(topic_id: str) -> dict:
    """Step 1: 生成场景分析文档（07a_scene_analysis.md）。"""
    work_dir = TEMP_DIR / topic_id
    draft_03_path = work_dir / "06_draft_03.md"
    if not draft_03_path.exists():
        raise FileNotFoundError(f"终稿不存在: {draft_03_path}")

    print(f"[cover_visual] Step 1/5: 生成场景分析...")
    analysis_path = generate_scene_analysis(topic_id)
    return {
        "status": "ok",
        "stage": "scene_analysis",
        "output": str(analysis_path),
    }


def step_prompts(topic_id: str, protagonists: list = None) -> dict:
    """Step 2: 从场景分析生成视觉提示词（07b_visual_prompts.md）。"""
    work_dir = TEMP_DIR / topic_id
    analysis_path = work_dir / "07a_scene_analysis.md"
    if not analysis_path.exists():
        raise FileNotFoundError(f"场景分析不存在: {analysis_path}")

    _, analysis_body = read_markdown(analysis_path)

    scenes = parse_scenes_from_analysis(analysis_body)
    if not scenes:
        raise RuntimeError("未能从场景分析中解析出任何场景")

    print(f"[cover_visual] Step 2/5: 生成视觉提示词，共 {len(scenes)} 个场景...")
    prompts_path = generate_visual_prompts(topic_id, protagonists or [], scenes)
    return {
        "status": "ok",
        "stage": "visual_prompts",
        "output": str(prompts_path),
        "scene_count": len(scenes),
    }


def step_csv(topic_id: str) -> dict:
    """Step 3: 生成图片和视频 CSV（07c_pic_prompts.csv + 07c_video_prompts.csv）。"""
    work_dir = TEMP_DIR / topic_id
    prompts_path = work_dir / "07b_visual_prompts.md"
    if not prompts_path.exists():
        raise FileNotFoundError(f"视觉提示词不存在: {prompts_path}")

    _, prompts_body = read_markdown(prompts_path)

    prompts = parse_prompts_from_output(prompts_body)
    if not prompts:
        raise RuntimeError("未能从提示词输出中解析出任何数据")

    print(f"[cover_visual] Step 3/5: 生成 CSV，共 {len(prompts)} 组提示词...")
    pic_csv_path, video_csv_path = write_csv_files(topic_id, prompts)
    return {
        "status": "ok",
        "stage": "csv_generated",
        "pic_csv": str(pic_csv_path),
        "video_csv": str(video_csv_path),
        "prompt_count": len(prompts),
    }


def step_pics(topic_id: str, indices: str = None) -> dict:
    """Step 4: 批量生成图片。"""
    work_dir = TEMP_DIR / topic_id
    pic_csv_path = work_dir / "07c_pic_prompts.csv"
    pic_out_dir = work_dir / "visuals" / "pics"
    if not pic_csv_path.exists():
        raise FileNotFoundError(f"图片 CSV 不存在: {pic_csv_path}")

    print(f"[cover_visual] Step 4/5: 批量生图{'（指定序号: ' + indices + '）' if indices else ''}...")
    success = batch_generate_images(pic_csv_path, pic_out_dir, indices)
    return {
        "status": "completed" if success else "failed",
        "stage": "pic_done",
        "pic_out": str(pic_out_dir),
    }


def step_videos(topic_id: str, indices: str = None) -> dict:
    """Step 5: 批量生成视频。"""
    work_dir = TEMP_DIR / topic_id
    video_csv_path = work_dir / "07c_video_prompts.csv"
    video_out_dir = work_dir / "visuals" / "videos"
    if not video_csv_path.exists():
        raise FileNotFoundError(f"视频 CSV 不存在: {video_csv_path}")

    print(f"[cover_visual] Step 5/5: 批量生视频{'（指定序号: ' + indices + '）' if indices else ''}...")
    success = batch_generate_videos(video_csv_path, video_out_dir, indices)
    return {
        "status": "completed" if success else "failed",
        "stage": "all_done",
        "video_out": str(video_out_dir),
    }


def cover_visual(topic_id: str, protagonists: list = None) -> dict:
    """
    视觉提示词节点：一键跑完前 3 个文本步骤（场景分析 → 提示词 → CSV）。
    不执行图片/视频生成（成本高，需单独调用 step_pics / step_videos）。

    参数:
        topic_id: 选题 ID
        protagonists: 角色名字列表（可选，如 ["Alice", "Bob"]）
    """
    work_dir = TEMP_DIR / topic_id
    draft_03_path = work_dir / "06_draft_03.md"
    if not draft_03_path.exists():
        raise FileNotFoundError(f"终稿不存在: {draft_03_path}")

    print("\n=== 视觉提示词生成（一键文本步骤）===")
    if protagonists:
        print(f"[cover_visual] 角色列表: {', '.join(protagonists)}")

    # Step 1: 场景分析
    result1 = step_analyze(topic_id)
    print(f"[cover_visual] 场景分析完成: {result1['output']}")

    # Step 2: 视觉提示词
    result2 = step_prompts(topic_id, protagonists)
    print(f"[cover_visual] 视觉提示词完成: {result2['output']}（{result2['scene_count']} 个场景）")

    # Step 3: CSV
    result3 = step_csv(topic_id)
    print(f"[cover_visual] CSV 生成完成:")
    print(f"  图片: {result3['pic_csv']}")
    print(f"  视频: {result3['video_csv']}")

    print("\n[cover_visual] 文本步骤全部完成。下一步请单独执行:")
    print(f"  python skills/director.py visual-pics {topic_id}")
    print(f"  python skills/director.py visual-videos {topic_id}")

    return {
        "status": "completed",
        "stage": "csv_generated",
        "analysis": result1["output"],
        "prompts": result2["output"],
        "pic_csv": result3["pic_csv"],
        "video_csv": result3["video_csv"],
    }


if __name__ == "__main__":
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "pilbRRboHAQ_001"
    # 支持传入多个角色名
    protagonists = sys.argv[2:] if len(sys.argv) > 2 else None
    result = cover_visual(tid, protagonists)
    print(f"\n完成: {result}")
