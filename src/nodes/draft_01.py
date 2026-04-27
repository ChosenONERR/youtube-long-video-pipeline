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


def count_english_words(text: str) -> int:
    """统计英文单词数。"""
    words = re.findall(r"[a-zA-Z]+", text)
    return len(words)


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
            print(f"[draft_01] API 异常（{e.__class__.__name__}），{wait}秒后第 {attempt + 1} 次重试...")
            time.sleep(wait)


def draft_01(topic_id: str) -> dict:
    """
    第一稿脚本节点（三子阶段）。

    子阶段A：基于 Hook + 大纲生成中文逐字稿
    子阶段B：中文逐字稿翻译为英文
    子阶段C：根据爆款模式润色英文脚本

    子阶段A需要人工确认（断点），确认后才会执行B和C。

    Args:
        topic_id: 选题唯一标识

    Returns:
        各阶段输出文件路径字典
    """
    work_dir = TEMP_DIR / topic_id
    hook_path = work_dir / "03_hook_outline.md"
    deconstruct_path = work_dir / "01_deconstruct.md"

    if not hook_path.exists():
        raise FileNotFoundError(f"Hook/大纲文件不存在: {hook_path}")
    if not deconstruct_path.exists():
        raise FileNotFoundError(f"拆爆款报告不存在: {deconstruct_path}")

    # 读取配置
    feishu = FeishuClient()
    video_duration = feishu.get_config("视频时长") or "10"
    target_chars = feishu.get_config("目标字数") or "2000"
    target_en_words = feishu.get_config("英文目标词数") or "1500"
    language = feishu.get_config("语言") or "英语"

    _, hook_body = read_markdown(hook_path)
    _, deconstruct_body = read_markdown(deconstruct_path)
    patterns = extract_patterns_from_deconstruct(deconstruct_body)

    result = {}

    # ========== 子阶段 A：中文逐字稿 ==========
    cn_path = work_dir / "04_draft_01_cn.md"
    cn_confirmed = work_dir / "04_draft_01_cn.confirmed"

    if not cn_path.exists():
        print("[draft_01] 子阶段A：生成中文逐字稿...")
        prompt = load_prompt("draft_01_cn", {
            "30s_hook": hook_body,
            "outline": hook_body,
            "视频时长": video_duration,
            "目标字数": target_chars,
            "语言": language,
        })

        kimi = KimiClient()
        resp = call_kimi_with_retry(
            kimi.client,
            model="kimi-k2.6",
            messages=[
                {"role": "system", "content": "你是 YouTube 口播脚本专家，擅长写自然流畅的中文逐字稿。"},
                {"role": "user", "content": prompt},
            ],
        )
        cn_text = resp.choices[0].message.content

        write_markdown(cn_path, {
            "选题ID": topic_id,
            "阶段": "第一稿-中文",
            "视频时长": f"{video_duration}分钟",
            "目标字数": target_chars,
            "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "状态": "待确认",
        }, cn_text)

        result["cn"] = cn_path
        print(f"[draft_01] 中文稿已保存: {cn_path}")
        print("[draft_01] [BREAK] 人工断点：请查看文件并确认后，再次运行本节点继续")
        return result

    if not cn_confirmed.exists():
        result["cn"] = cn_path
        print(f"[draft_01] 中文稿待确认: {cn_path}")
        print("[draft_01] [BREAK] 人工断点：请查看文件并确认后，再次运行本节点继续")
        return result

    print("[draft_01] 中文稿已确认，继续执行子阶段B和C...")
    result["cn"] = cn_path

    # ========== 子阶段 B：中译英 ==========
    en_path = work_dir / "04_draft_01_en.md"

    if not en_path.exists():
        print("[draft_01] 子阶段B：翻译为英文...")
        _, cn_text = read_markdown(cn_path)

        prompt = load_prompt("draft_01_translate", {"中文脚本": cn_text})

        kimi = KimiClient()
        resp = call_kimi_with_retry(
            kimi.client,
            model="kimi-k2.6",
            messages=[
                {"role": "system", "content": "你是专业中英双语翻译，擅长口播脚本翻译。"},
                {"role": "user", "content": prompt},
            ],
        )
        en_text = resp.choices[0].message.content

        write_markdown(en_path, {
            "选题ID": topic_id,
            "阶段": "第一稿-英文初译",
            "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "状态": "自动翻译",
        }, en_text)

        result["en"] = en_path
        print(f"[draft_01] 英文初译已保存: {en_path}")
    else:
        result["en"] = en_path
        print(f"[draft_01] 使用已有英文初译: {en_path}")

    # ========== 子阶段 C：英文口播润色 ==========
    polished_path = work_dir / "04_draft_01_polished.md"

    if not polished_path.exists():
        print("[draft_01] 子阶段C：润色为 YouTube 口播风格...")
        _, en_text = read_markdown(en_path)

        prompt = load_prompt("draft_01_polish", {
            "拆爆款模式": patterns,
            "英文脚本": en_text,
            "目标字数": target_en_words,
            "差额字数": "200",
            "语言": language,
        })

        kimi = KimiClient()
        resp = call_kimi_with_retry(
            kimi.client,
            model="kimi-k2.6",
            messages=[
                {"role": "system", "content": "你是 YouTube 英文口播脚本润色专家。"},
                {"role": "user", "content": prompt},
            ],
        )
        polished_text = resp.choices[0].message.content

        # 检查字数
        word_count = count_english_words(polished_text)
        target = int(target_en_words)
        diff = word_count - target

        # 如果偏差 >= 100，触发补充
        if abs(diff) >= 100:
            print(f"[draft_01] 字数偏差 {diff} 词，触发补充...")
            supplement_prompt = f"""当前英文脚本字数为 {word_count}，目标为 {target}，偏差 {diff} 词。

请基于以下要求调整：
{"补充约 " + str(abs(diff)) + " 词" if diff < 0 else "精简约 " + str(abs(diff)) + " 词"}

【爆款脚本模式参考】
{patterns}

【当前英文脚本】
{polished_text}

要求：
1. 保留核心逻辑和结构
2. {"增加描述让内容更丰满，标记【新增】" if diff < 0 else "删除冗余描述，保留核心信息"}
3. 不要新的故事，不要说教
4. 保持 YouTube 口播风格
"""
            resp2 = call_kimi_with_retry(
                kimi.client,
                model="kimi-k2.6",
                messages=[
                    {"role": "system", "content": "你是 YouTube 脚本调整专家。"},
                    {"role": "user", "content": supplement_prompt},
                ],
            )
            polished_text = resp2.choices[0].message.content
            word_count = count_english_words(polished_text)

        write_markdown(polished_path, {
            "选题ID": topic_id,
            "阶段": "第一稿-英文润色",
            "英文单词数": word_count,
            "预估时长": f"约 {word_count // 130} 分钟（按130词/分钟）",
            "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "状态": "待确认",
        }, polished_text)

        result["polished"] = polished_path
        print(f"[draft_01] 润色稿已保存: {polished_path}")
        print(f"[draft_01] 英文单词数: {word_count}，预估时长: 约 {word_count // 130} 分钟")
    else:
        result["polished"] = polished_path
        print(f"[draft_01] 使用已有润色稿: {polished_path}")

    print("[draft_01] 第一稿全部子阶段完成")
    return result


def extract_patterns_from_deconstruct(text: str) -> str:
    """从拆爆款报告中提取'可复用核心机制'和'模仿建议'部分。"""
    # 找到"模仿建议"部分
    idx = text.find("# 模仿建议")
    if idx != -1:
        return text[idx:].strip()
    # 备选：找到"原视频脚本转录"之前的分析部分
    idx2 = text.find("# 原视频脚本转录")
    if idx2 != -1:
        return text[:idx2].strip()
    return text.strip()


if __name__ == "__main__":
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "pilbRRboHAQ_001"
    result = draft_01(tid)
    for key, path in result.items():
        print(f"  {key}: {path}")
