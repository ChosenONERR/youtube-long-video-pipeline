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


def extract_topic_by_index(text: str, index: int) -> str:
    """从选题文件中提取指定索引的选题内容。"""
    pattern = rf"## 选题 {index}\b.*?(?=## 选题 \d+\b|$)"
    match = re.search(pattern, text, re.DOTALL)
    if not match:
        # 尝试不加标题后缀的匹配
        pattern = rf"## 选题 {index}.*?(?=## 选题 \d+|$)"
        match = re.search(pattern, text, re.DOTALL)
    return match.group(0).strip() if match else ""


def extract_deconstruct_patterns(text: str) -> str:
    """从拆爆款报告中提取'模式/结构'部分（分析框架 + 模仿建议），跳过转录。"""
    # 找到转录部分之前的所有内容
    transcript_marker = "# 原视频脚本转录"
    idx = text.find(transcript_marker)
    if idx != -1:
        return text[:idx].strip()
    return text.strip()


def generate_hook_outline(topic_id: str, selected_topic_index: int = 3) -> Path:
    """
    30秒开头 Hook + 主题大纲节点。

    基于拆爆款报告的内容模式和选中的选题，生成详细的30s Hook和主题大纲。

    Args:
        topic_id: 选题唯一标识
        selected_topic_index: 用户选中的选题编号（默认3）

    Returns:
        03_hook_outline.md 文件路径
    """
    work_dir = TEMP_DIR / topic_id
    deconstruct_path = work_dir / "01_deconstruct.md"
    topics_path = work_dir / "02_topics.md"
    outline_path = work_dir / "03_hook_outline.md"

    if not deconstruct_path.exists():
        raise FileNotFoundError(f"拆爆款报告不存在: {deconstruct_path}")
    if not topics_path.exists():
        raise FileNotFoundError(f"选题文件不存在: {topics_path}")

    # 1. 读取拆爆款报告中的模式/结构
    _, deconstruct_body = read_markdown(deconstruct_path)
    patterns = extract_deconstruct_patterns(deconstruct_body)

    # 2. 读取选中的选题内容
    _, topics_body = read_markdown(topics_path)
    selected_topic = extract_topic_by_index(topics_body, selected_topic_index)

    if not selected_topic:
        raise ValueError(f"未找到选题 {selected_topic_index}")

    # 3. 生成 Hook + 大纲
    if not outline_path.exists():
        print(f"[hook_outline] 正在为选题 {selected_topic_index} 生成 30s Hook + 主题大纲...")

        # 组合提示词上下文
        context = f"""【选中选题】
{selected_topic}

【拆爆款内容模式/结构】
{patterns}
"""

        prompt = load_prompt("hook_outline", {"拆爆款模式": context})

        kimi = KimiClient()
        result = kimi.client.chat.completions.create(
            model="kimi-k2.6",
            messages=[
                {"role": "system", "content": "你是 YouTube 口播脚本专家，擅长设计高转化 Hook 和结构化大纲。"},
                {"role": "user", "content": prompt},
            ],
        )
        outline_text = result.choices[0].message.content

        write_markdown(outline_path, {
            "选题ID": topic_id,
            "选中选题编号": selected_topic_index,
            "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "状态": "待确认",
        }, outline_text)
        print(f"[hook_outline] 已保存: {outline_path}")
    else:
        print(f"[hook_outline] 使用已有文件: {outline_path}")

    return outline_path


if __name__ == "__main__":
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "pilbRRboHAQ_001"
    idx = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    result = generate_hook_outline(tid, idx)
    print(f"\n完成: {result}")
