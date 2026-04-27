import os
import time
from pathlib import Path
from datetime import datetime

from openai import InternalServerError, APITimeoutError, APIConnectionError

from src.clients.yunwu_client import YunwuClient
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


def call_yunwu_with_retry(yunwu_client, messages: list, max_retries: int = 3):
    """调用 Yunwu API，遇到超时/服务器错误时自动重试。"""
    for attempt in range(max_retries + 1):
        try:
            return yunwu_client.chat(messages=messages)
        except (InternalServerError, APITimeoutError, APIConnectionError) as e:
            if attempt == max_retries:
                raise
            wait = 10 * (attempt + 1)
            print(f"[draft_02] API 异常（{e.__class__.__name__}），{wait}秒后第 {attempt + 1} 次重试...")
            time.sleep(wait)


def extract_patterns_from_deconstruct(text: str) -> str:
    """从拆爆款报告中提取'可复用核心机制'和'模仿建议'部分。"""
    idx = text.find("# 模仿建议")
    if idx != -1:
        return text[idx:].strip()
    idx2 = text.find("# 原视频脚本转录")
    if idx2 != -1:
        return text[:idx2].strip()
    return text.strip()


def draft_02(topic_id: str) -> Path:
    """
    第二稿脚本节点：云雾 Claude 精修。

    基于 draft_01 的润色稿，用 Claude 的长上下文理解能力进行深度精修。
    输出 05_draft_02.md。

    Args:
        topic_id: 选题唯一标识

    Returns:
        05_draft_02.md 文件路径
    """
    work_dir = TEMP_DIR / topic_id
    polished_path = work_dir / "04_draft_01_polished.md"
    deconstruct_path = work_dir / "01_deconstruct.md"
    hook_outline_path = work_dir / "03_hook_outline.md"
    output_path = work_dir / "05_draft_02.md"

    if not polished_path.exists():
        raise FileNotFoundError(f"润色稿不存在: {polished_path}")
    if not deconstruct_path.exists():
        raise FileNotFoundError(f"拆爆款报告不存在: {deconstruct_path}")

    # 读取配置
    feishu = FeishuClient()
    language = feishu.get_config("语言") or "英语"

    # 读取输入文件
    _, polished_body = read_markdown(polished_path)
    _, deconstruct_body = read_markdown(deconstruct_path)
    patterns = extract_patterns_from_deconstruct(deconstruct_body)

    if output_path.exists():
        print(f"[draft_02] 使用已有精修稿: {output_path}")
        return output_path

    print("[draft_02] 正在用云雾 Claude 精修脚本...")

    prompt = load_prompt("draft_02", {
        "润色稿": polished_body,
        "拆爆款模式": patterns,
        "语言": language,
    })

    yunwu = YunwuClient()
    polished_text = call_yunwu_with_retry(
        yunwu,
        messages=[
            {"role": "system", "content": "你是顶级的 YouTube 英文口播脚本编辑，擅长让脚本更像 native speaker 的自然表达。"},
            {"role": "user", "content": prompt},
        ],
    )

    # 统计字数
    import re
    words = re.findall(r"[a-zA-Z]+", polished_text)
    word_count = len(words)

    write_markdown(output_path, {
        "选题ID": topic_id,
        "阶段": "第二稿-云雾Claude精修",
        "英文单词数": word_count,
        "预估时长": f"约 {word_count // 130} 分钟（按130词/分钟）",
        "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "状态": "待确认",
    }, polished_text)

    print(f"[draft_02] 精修稿已保存: {output_path}")
    print(f"[draft_02] 英文单词数: {word_count}，预估时长: 约 {word_count // 130} 分钟")
    return output_path


if __name__ == "__main__":
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "pilbRRboHAQ_001"
    result = draft_02(tid)
    print(f"\n完成: {result}")
