import re
from pathlib import Path
from datetime import datetime


def read_markdown(path: Path) -> tuple:
    """
    读取带 YAML Frontmatter 的 Markdown 文件。
    返回 (frontmatter_dict, body_str)
    """
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.DOTALL)
    if not match:
        return {}, text

    fm_text, body = match.group(1), match.group(2)
    fm = {}
    for line in fm_text.strip().split("\n"):
        if ":" in line:
            key, val = line.split(":", 1)
            fm[key.strip()] = val.strip()
    return fm, body


def write_markdown(path: Path, frontmatter: dict, body: str):
    """写入带 YAML Frontmatter 的 Markdown 文件。"""
    fm_lines = [f"{k}: {v}" for k, v in frontmatter.items()]
    fm_block = "---\n" + "\n".join(fm_lines) + "\n---\n\n"
    path.write_text(fm_block + body, encoding="utf-8")


def generate_topic_id(url: str) -> str:
    """从 YouTube URL 生成选题ID。"""
    # 提取 video id
    import re
    m = re.search(r"[?&]v=([a-zA-Z0-9_-]{11})", url)
    vid = m.group(1) if m else "unknown"
    return f"{datetime.now().strftime('%Y%m%d')}_{vid}"
