import os
import re
from pathlib import Path
from datetime import datetime

from src.clients.kimi_client import KimiClient
from src.clients.feishu_client import FeishuClient
from src.utils.protocol import read_markdown, write_markdown


PROMPTS_DIR = Path(__file__).parent.parent / "prompts"
TEMP_DIR = Path(__file__).parent.parent.parent / "temp"


def load_prompt(name: str, replacements: dict = None) -> str:
    path = PROMPTS_DIR / f"{name}.txt"
    if not path.exists():
        raise FileNotFoundError(f"Prompt not found: {path}")
    text = path.read_text(encoding="utf-8")
    if replacements:
        for key, val in replacements.items():
            text = text.replace(f"{{{{{key}}}}}", str(val))
    return text


def extract_topic_titles(text: str) -> list:
    """从已有选题文本中提取标题列表，用于上下文去重。"""
    titles = []
    for line in text.split("\n"):
        m = re.search(r"## 选题 \d+\s*(.*)", line)
        if m:
            titles.append(m.group(1).strip())
    return titles


def generate_topics(topic_id: str, track: str = None) -> Path:
    """
    出选题节点（支持追加模式 + 对话上下文）。

    基于拆爆款报告生成原创选题，保存到 02_topics.md。
    如果文件已存在，读取已有选题作为上下文，追加新选题。

    Args:
        topic_id: 选题唯一标识
        track: 赛道名称，如未传入则从飞书 config 表读取

    Returns:
        02_topics.md 文件路径
    """
    work_dir = TEMP_DIR / topic_id
    deconstruct_path = work_dir / "01_deconstruct.md"
    topics_path = work_dir / "02_topics.md"

    if not deconstruct_path.exists():
        raise FileNotFoundError(f"拆爆款报告不存在: {deconstruct_path}")

    # 1. 读取拆爆款报告
    _, deconstruct_body = read_markdown(deconstruct_path)

    # 2. 获取赛道和语言
    feishu = FeishuClient()
    if not track:
        track = feishu.get_config("赛道") or "揭秘现代生活陷阱"
    language = feishu.get_config("语言") or "英语"

    # 3. 检查是否已有选题（追加模式）
    existing_topics = ""
    existing_titles = []
    start_index = 1
    round_num = 1

    if topics_path.exists():
        existing_fm, existing_body = read_markdown(topics_path)
        existing_topics = existing_body
        existing_titles = extract_topic_titles(existing_body)
        start_index = len(existing_titles) + 1
        round_num = existing_body.count("# 第") + 1
        print(f"[generate_topics] 发现已有 {len(existing_titles)} 个选题，继续生成选题 {start_index}-{start_index + 4}")

    # 4. 构建提示词
    prompt = load_prompt("generate_topics", {
        "拆爆款输出": deconstruct_body,
        "赛道": track,
        "语言": language,
    })

    # 如果已有选题，追加上下文要求
    if existing_titles:
        context = "\n\n【重要：以下选题已生成，请确保新选题完全不同】\n"
        for i, title in enumerate(existing_titles, 1):
            context += f"- 选题 {i}: {title or '（无标题）'}\n"
        context += "\n请生成5个与以上方向完全不同的原创选题，探索更多元化的内容角度。"
        prompt += context

    # 5. 生成选题
    print(f"[generate_topics] 正在生成第 {round_num} 轮选题...")
    kimi = KimiClient()

    messages = [
        {"role": "system", "content": "你是 YouTube 内容策略专家，擅长根据爆款分析生成原创选题。"},
        {"role": "user", "content": prompt},
    ]

    result = kimi.client.chat.completions.create(
        model="kimi-k2.6",
        messages=messages,
    )
    new_topics_text = result.choices[0].message.content

    # 6. 修正选题编号（从 start_index 开始）
    def renumber_topics(text: str, offset: int) -> str:
        """把选题编号统一加上 offset。"""
        lines = text.split("\n")
        result_lines = []
        for line in lines:
            m = re.match(r"^(## 选题 )(\d+)(\s*.*)", line)
            if m:
                old_num = int(m.group(2))
                new_num = old_num + offset - 1
                title = m.group(3).strip()
                if title:
                    result_lines.append(f"## 选题 {new_num} {title}")
                else:
                    result_lines.append(f"## 选题 {new_num}")
            else:
                result_lines.append(line)
        return "\n".join(result_lines)

    new_topics_text = renumber_topics(new_topics_text, start_index)

    # 7. 合并保存
    if existing_topics:
        # 追加模式：保留原有内容，添加分隔线和新一轮
        separator = f"\n\n---\n\n# 第 {round_num} 轮选题\n\n"
        combined = existing_topics + separator + new_topics_text
        # 更新 frontmatter
        fm = {
            "选题ID": topic_id,
            "赛道": track,
            "最后更新时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "总选题数": start_index + 4,
            "状态": "待确认",
        }
        write_markdown(topics_path, fm, combined)
    else:
        # 首次生成
        write_markdown(topics_path, {
            "选题ID": topic_id,
            "赛道": track,
            "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "总选题数": 5,
            "状态": "待确认",
        }, new_topics_text)

    print(f"[generate_topics] 选题已保存: {topics_path}")
    if existing_titles:
        print(f"[generate_topics] 当前共 {start_index + 4} 个选题（1-{start_index - 1} 为历史，{start_index}-{start_index + 4} 为新增）")

    return topics_path


if __name__ == "__main__":
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "pilbRRboHAQ_001"
    result = generate_topics(tid)
    print(f"\n完成: {result}")
