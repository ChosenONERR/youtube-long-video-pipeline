#!/usr/bin/env python3
"""
总导演 Skill：自动检测队列状态并推进，或执行指定节点。

用法：
    python skills/director.py <command> [args...]

命令：
    deconstruct <youtube_url> [topic_id]  拆爆款
    status                                  查看队列状态
"""
import sys
import os
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

# 把项目根目录加入路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.nodes.deconstruct import deconstruct
from src.nodes.generate_topics import generate_topics
from src.nodes.hook_outline import generate_hook_outline
from src.nodes.draft_01 import draft_01
from src.nodes.draft_02 import draft_02
from src.nodes.draft_03 import draft_03
from src.nodes.audio import audio
from src.nodes.cover_visual import (
    cover_visual,
    step_analyze,
    step_prompts,
    step_csv,
    step_pics,
    step_videos,
)
from src.nodes.jianyin_draft import jianyin_draft
from src.utils.protocol import generate_topic_id


def main():
    if len(sys.argv) < 2:
        print("用法: python skills/director.py <command> [args...]")
        print("命令: deconstruct <youtube_url> [topic_id], topics <topic_id>, hook <topic_id> [index], draft-01 <topic_id>, draft-02 <topic_id>, draft-03 <topic_id>, audio <topic_id>, cover-visual <topic_id> [角色1 角色2 ...], visual-analyze <topic_id>, visual-prompts <topic_id> [角色1 角色2 ...], visual-csv <topic_id>, visual-pics <topic_id> [--indices 1,3,5], visual-videos <topic_id> [--indices 1,3,5], jianyin-draft <topic_id>, status")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "deconstruct":
        if len(sys.argv) < 3:
            print("用法: python skills/director.py deconstruct <youtube_url> [topic_id]")
            sys.exit(1)
        url = sys.argv[2]
        tid = sys.argv[3] if len(sys.argv) > 3 else generate_topic_id(url)
        print(f"[director] 启动拆爆款: {url} -> topic_id={tid}")
        result = deconstruct(url, tid)
        print(f"[director] 完成: {result}")

    elif cmd == "topics":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        print(f"[director] 启动出选题: {tid}")
        result = generate_topics(tid)
        print(f"[director] 选题已生成: {result}")
        print("[director] 请查看文件后回复'确认选题 X'继续")

    elif cmd == "hook":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        idx = int(sys.argv[3]) if len(sys.argv) > 3 else 3
        print(f"[director] 生成30s Hook + 大纲: 选题{idx}")
        result = generate_hook_outline(tid, idx)
        print(f"[director] 完成: {result}")

    elif cmd == "draft-01":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        print(f"[director] 启动第一稿: {tid}")
        result = draft_01(tid)
        for key, path in result.items():
            print(f"[director] {key}: {path}")

    elif cmd == "draft-02":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        print(f"[director] 启动第二稿: {tid}")
        result = draft_02(tid)
        print(f"[director] 完成: {result}")

    elif cmd == "draft-03":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        print(f"[director] 启动第三稿（合规检查）: {tid}")
        result = draft_03(tid)
        for key, path in result.items():
            print(f"[director] {key}: {path}")

    elif cmd == "audio":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        print(f"[director] 启动音频生成: {tid}")
        result = audio(tid)
        print(f"[director] 完成: {result}")

    elif cmd == "cover-visual":
        if len(sys.argv) < 3:
            print("用法: python skills/director.py cover-visual <topic_id> [角色1 角色2 ...]")
            sys.exit(1)
        tid = sys.argv[2]
        protagonists = sys.argv[3:] if len(sys.argv) > 3 else None
        print(f"[director] 启动视觉提示词生成（一键文本步骤）: {tid}, 角色={protagonists}")
        result = cover_visual(tid, protagonists)
        for key, path in result.items():
            print(f"[director] {key}: {path}")

    elif cmd == "visual-analyze":
        if len(sys.argv) < 3:
            print("用法: python skills/director.py visual-analyze <topic_id>")
            sys.exit(1)
        tid = sys.argv[2]
        print(f"[director] 生成场景分析: {tid}")
        result = step_analyze(tid)
        print(f"[director] 完成: {result}")

    elif cmd == "visual-prompts":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        protagonists = sys.argv[3:] if len(sys.argv) > 3 else None
        print(f"[director] 生成视觉提示词: {tid}, 角色={protagonists}")
        result = step_prompts(tid, protagonists)
        print(f"[director] 完成: {result}")

    elif cmd == "visual-csv":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        print(f"[director] 生成 CSV: {tid}")
        result = step_csv(tid)
        print(f"[director] 完成: {result}")

    elif cmd == "visual-pics":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        indices = None
        if len(sys.argv) > 4 and sys.argv[3] == "--indices":
            indices = sys.argv[4]
        print(f"[director] 批量生图: {tid}" + (f" (序号: {indices})" if indices else ""))
        result = step_pics(tid, indices)
        print(f"[director] 完成: {result}")

    elif cmd == "visual-videos":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        indices = None
        if len(sys.argv) > 4 and sys.argv[3] == "--indices":
            indices = sys.argv[4]
        print(f"[director] 批量生视频: {tid}" + (f" (序号: {indices})" if indices else ""))
        result = step_videos(tid, indices)
        print(f"[director] 完成: {result}")

    elif cmd == "jianyin-draft":
        tid = sys.argv[2] if len(sys.argv) > 2 else "pilbRRboHAQ_001"
        print(f"[director] 生成剪映草稿: {tid}")
        result = jianyin_draft(tid)
        print(f"[director] 完成: {result}")

    elif cmd == "status":
        print("[director] 队列状态查询（TODO）")

    else:
        print(f"未知命令: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    main()
