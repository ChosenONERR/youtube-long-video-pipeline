import os
import re
import time
from pathlib import Path
from datetime import datetime

from openai import InternalServerError, APITimeoutError, APIConnectionError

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


def call_kimi_with_retry(kimi_client, model: str, messages: list, max_retries: int = 3):
    """调用 Kimi API，遇到 504/超时/连接错误时自动重试。"""
    for attempt in range(max_retries + 1):
        try:
            return kimi_client.chat.completions.create(
                model=model,
                messages=messages,
            )
        except (InternalServerError, APITimeoutError, APIConnectionError) as e:
            if attempt == max_retries:
                raise
            wait = 10 * (attempt + 1)
            print(f"[draft_03] API 异常（{e.__class__.__name__}），{wait}秒后第 {attempt + 1} 次重试...")
            time.sleep(wait)


def extract_final_script(text: str) -> str:
    """从审核输出中提取【最终稿】部分。"""
    marker = "【最终稿】"
    idx = text.find(marker)
    if idx != -1:
        return text[idx + len(marker):].strip()
    # 备选：找 "---" 后面的内容
    parts = text.split("---")
    if len(parts) >= 3:
        return parts[-1].strip()
    return text.strip()


def draft_03(topic_id: str) -> dict:
    """
    第三稿脚本节点：合规检查与最终稿输出。

    基于 draft_02 的精修稿，进行 YouTube 社区准则、FTC 披露、
    事实准确性、语言自然度、结构完整性审核。
    输出 06_draft_03.md（含审核报告 + 最终稿）。

    Args:
        topic_id: 选题唯一标识

    Returns:
        包含 report 和 final 文件路径的字典
    """
    work_dir = TEMP_DIR / topic_id
    draft_02_path = work_dir / "05_draft_02.md"
    output_path = work_dir / "06_draft_03.md"

    if not draft_02_path.exists():
        raise FileNotFoundError(f"精修稿不存在: {draft_02_path}")

    # 读取配置
    feishu = FeishuClient()
    language = feishu.get_config("语言") or "英语"

    _, draft_02_body = read_markdown(draft_02_path)

    if output_path.exists():
        print(f"[draft_03] 使用已有审核稿: {output_path}")
        _, output_body = read_markdown(output_path)
        final_text = extract_final_script(output_body)
        return {"report": output_path, "final": output_path}

    print("[draft_03] 正在进行合规检查...")

    prompt = load_prompt("draft_03", {
        "精修稿": draft_02_body,
        "语言": language,
    })

    kimi = KimiClient()
    resp = call_kimi_with_retry(
        kimi.client,
        model="kimi-k2.6",
        messages=[
            {"role": "system", "content": "你是 YouTube 内容合规与质量审核专家。"},
            {"role": "user", "content": prompt},
        ],
    )
    output_text = resp.choices[0].message.content

    # 提取最终稿
    final_text = extract_final_script(output_text)
    word_count = len(re.findall(r"[a-zA-Z]+", final_text))

    write_markdown(output_path, {
        "选题ID": topic_id,
        "阶段": "第三稿-合规审核与终稿",
        "英文单词数": word_count,
        "预估时长": f"约 {word_count // 130} 分钟（按130词/分钟）",
        "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "状态": "待确认",
    }, output_text)

    print(f"[draft_03] 审核稿已保存: {output_path}")
    print(f"[draft_03] 英文单词数: {word_count}，预估时长: 约 {word_count // 130} 分钟")
    return {"report": output_path, "final": output_path}


if __name__ == "__main__":
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "pilbRRboHAQ_001"
    result = draft_03(tid)
    for key, path in result.items():
        print(f"  {key}: {path}")
