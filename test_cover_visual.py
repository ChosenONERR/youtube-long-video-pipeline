"""测试 cover_visual 节点的前两步（场景分析 + 视觉提示词生成）"""
import sys
import os
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, "D:/projects/tools/youtube-long-video-pipeline")

# 加载 .env，确保 API key 可用
from dotenv import load_dotenv
load_dotenv("D:/projects/tools/youtube-long-video-pipeline/.env")
print(f"MOONSHOT_API_KEY loaded: {'yes' if os.getenv('MOONSHOT_API_KEY') else 'NO'}")

from src.nodes.cover_visual import (
    extract_clean_script,
    generate_scene_analysis,
    generate_visual_prompts,
    parse_scenes_from_analysis,
    read_markdown,
    write_csv_files,
    parse_prompts_from_output,
)
from pathlib import Path

TOPIC_ID = "pilbRRboHAQ_001"
WORK_DIR = Path("D:/projects/tools/youtube-long-video-pipeline/temp") / TOPIC_ID
PROTAGONIST = "Alex"  # 测试用主角名字

# Step 0: 测试提取干净脚本
print("=" * 50)
print("Step 0: 测试 extract_clean_script")
print("=" * 50)
draft_path = WORK_DIR / "06_draft_03.md"
_, draft_body = read_markdown(draft_path)
clean = extract_clean_script(draft_body)
print(f"原稿字符数: {len(draft_body)}")
print(f"清洗后字符数: {len(clean)}")
print(f"前 500 字符预览:\n{clean[:500]}\n...")
print(f"[OK] 提取干净脚本成功，共 {len(clean)} 字符\n")

# Step 1: 生成场景分析
print("=" * 50)
print("Step 1: 生成场景分析 (调用 Kimi API)")
print("=" * 50)
try:
    analysis_path = generate_scene_analysis(TOPIC_ID, PROTAGONIST)
    print(f"[OK] 场景分析已保存到: {analysis_path}\n")
except Exception as e:
    print(f"[FAIL] 场景分析生成失败: {e}")
    sys.exit(1)

# 解析场景
_, analysis_body = read_markdown(analysis_path)
scenes = parse_scenes_from_analysis(analysis_body)
print(f"解析出 {len(scenes)} 个场景:")
for s in scenes[:5]:
    print(f"  场景 {s['index']}: {s['scene_type']} -- {s['script'][:60]}...")
if len(scenes) > 5:
    print(f"  ... 还有 {len(scenes)-5} 个场景")
print()

# Step 2: 生成视觉提示词
print("=" * 50)
print("Step 2: 生成视觉提示词 (调用 Kimi API)")
print("=" * 50)
try:
    prompts_path = generate_visual_prompts(TOPIC_ID, PROTAGONIST, scenes)
    print(f"[OK] 视觉提示词已保存到: {prompts_path}\n")
except Exception as e:
    print(f"[FAIL] 视觉提示词生成失败: {e}")
    sys.exit(1)

# Step 3: 生成 CSV
print("=" * 50)
print("Step 3: 生成 CSV 文件")
print("=" * 50)
_, prompts_body = read_markdown(prompts_path)
prompts = parse_prompts_from_output(prompts_body)
print(f"解析出 {len(prompts)} 组提示词")
if prompts:
    pic_csv, video_csv = write_csv_files(TOPIC_ID, PROTAGONIST, prompts)
    print(f"[OK] 图片 CSV: {pic_csv}")
    print(f"[OK] 视频 CSV: {video_csv}")

print("\n[PASS] 全部测试通过！")
