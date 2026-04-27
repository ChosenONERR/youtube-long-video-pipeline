#!/usr/bin/env python3
"""
批量 Dreamina 生图脚本（jimeng-cli 版）
支持：CSV 批量读取、参考图自动匹配、两阶段提交+下载
"""

import argparse
import csv
import io
import logging
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

if sys.stdout.encoding != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass


def _resolve_dreamina_cmd() -> str:
    for candidate in ["dreamina.exe", "dreamina"]:
        result = subprocess.run(
            ["where", candidate] if sys.platform == "win32" else ["which", candidate],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            path = result.stdout.strip().splitlines()[0].strip()
            if Path(path).exists():
                return path
    # fallback to common locations
    home = Path.home()
    for p in [
        home / "bin" / "dreamina.exe",
        home / "bin" / "dreamina",
        home / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages" / "Jimeng.DreaminaCLI_Microsoft.Winget.Source_8wekyb3d8bbwe" / "dreamina.exe",
    ]:
        if p.exists():
            return str(p)
    return "dreamina"


DREAMINA_CMD = _resolve_dreamina_cmd()

# ============== 配置常量 ==============
DEFAULT_MODEL_VERSION = "5.0"
DEFAULT_RATIO = "16:9"
DEFAULT_RESOLUTION_TYPE = "2k"
REFERENCES_DIR = "references"
POLL_INTERVAL_SECONDS = 5
MAX_POLL_SECONDS = 180
SUBMIT_RETRY_COUNT = 1
SUBMIT_RETRY_DELAY_SECONDS = 10
# ======================================


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="批量 Dreamina 生图脚本")
    parser.add_argument("--csv", required=True, help="含文生图 Prompt 的 CSV 文件路径")
    parser.add_argument("--out", required=True, help="输出文件夹路径")
    parser.add_argument(
        "--indices",
        default="",
        help="只执行指定序号，多个用逗号分隔，例如：4,6,12,13",
    )
    return parser.parse_args()


def setup_logging(out_dir: Path) -> logging.Logger:
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_file = out_dir / f"run-{timestamp}.log"

    logger = logging.getLogger("batch_generate")
    logger.setLevel(logging.DEBUG)
    logger.handlers = []

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    file_handler.setFormatter(fmt)
    console_handler.setFormatter(fmt)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def read_csv(csv_path: Path, logger: logging.Logger) -> list[dict]:
    rows = []
    seen_indices = set()

    # 自动检测编码
    raw_bytes = csv_path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb2312", "gb18030"):
        try:
            text = raw_bytes.decode(enc)
            logger.info(f"CSV 编码识别为: {enc}")
            break
        except UnicodeDecodeError:
            continue
    else:
        logger.error("CSV 文件编码无法识别，请保存为 UTF-8 或 GBK")
        sys.exit(1)

    stream = io.StringIO(text, newline="")
    reader = csv.DictReader(stream)
    headers = set(reader.fieldnames or [])
    required = {"序号", "文生图提示词", "风格提示词"}
    if not required.issubset(headers):
        missing = required - headers
        logger.error(f"CSV 表头缺少必填列: {missing}")
        sys.exit(1)

    for row in reader:
        index_str = row.get("序号", "").strip()
        prompt = row.get("文生图提示词", "").strip()
        style = row.get("风格提示词", "").strip()

        if not index_str:
            continue
        if index_str in seen_indices:
            logger.error(f"CSV 中序号重复: {index_str}")
            sys.exit(1)
        seen_indices.add(index_str)

        full_prompt = prompt + style
        rows.append({
            "index": index_str,
            "prompt": prompt,
            "style": style,
            "full_prompt": full_prompt,
        })

    logger.info(f"共读取 {len(rows)} 条 Prompt")
    return rows


def scan_references(script_dir: Path, logger: logging.Logger) -> list[tuple[str, Path]]:
    ref_dir = script_dir / REFERENCES_DIR
    if not ref_dir.exists() or not ref_dir.is_dir():
        logger.info(f"参考图文件夹不存在: {ref_dir}，按无参考图处理")
        return []

    refs = []
    for p in ref_dir.iterdir():
        if p.is_file():
            name = p.stem
            refs.append((name, p))

    logger.info(f"扫描到 {len(refs)} 张参考图")
    return refs


def match_references(full_prompt: str, refs: list[tuple[str, Path]]) -> list[Path]:
    matched = []
    for name, path in refs:
        if name in full_prompt:
            matched.append(path)
    return matched


def extract_field(text: str, key: str) -> str | None:
    m = re.search(rf'"{key}"\s*:\s*"([^"]+)"', text)
    if m:
        return m.group(1)
    m = re.search(rf'{key}["\s:]+([^"\s,\n\r]+)', text)
    if m:
        return m.group(1)
    return None


def submit_task(row: dict, images: list[Path], logger: logging.Logger) -> dict | None:
    full_prompt = row["full_prompt"]
    has_images = len(images) > 0
    cmd = [DREAMINA_CMD, "image2image" if has_images else "text2image"]

    if has_images:
        for img in images:
            cmd.extend(["--images", str(img)])

    cmd.extend(["--prompt", full_prompt])
    cmd.extend(["--ratio", DEFAULT_RATIO])
    cmd.extend(["--resolution_type", DEFAULT_RESOLUTION_TYPE])
    cmd.extend(["--model_version", DEFAULT_MODEL_VERSION])

    logger.info(f"[{row['index']}] 提交任务 | 模式: {'图生图' if has_images else '文生图'} | 参考图: {len(images)} 张")
    logger.debug(f"命令: {' '.join(cmd)}")

    for attempt in range(SUBMIT_RETRY_COUNT + 1):
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        submit_id = extract_field(output, "submit_id")
        gen_status = extract_field(output, "gen_status")
        fail_reason = extract_field(output, "fail_reason")

        record = {
            "index": row["index"],
            "prompt": full_prompt,
            "mode": "image2image" if has_images else "text2image",
            "images": [str(i) for i in images],
            "cmd": cmd,
            "submit_id": submit_id,
            "gen_status": gen_status,
            "fail_reason": fail_reason,
            "output": output.strip(),
            "submitted_at": datetime.now().isoformat(),
        }

        if submit_id and gen_status != "fail":
            logger.info(f"[{row['index']}] 提交成功 | submit_id: {submit_id} | status: {gen_status}")
            return record

        logger.warning(f"[{row['index']}] 提交失败（第 {attempt + 1} 次） | 原因: {fail_reason or '未知'}")
        if attempt < SUBMIT_RETRY_COUNT:
            logger.info(f"[{row['index']}] {SUBMIT_RETRY_DELAY_SECONDS} 秒后重试...")
            time.sleep(SUBMIT_RETRY_DELAY_SECONDS)
        else:
            logger.error(f"[{row['index']}] 提交最终失败")
            logger.debug(f"输出: {output.strip()[:500]}")
            return record

    return None


def get_next_counter(out_dir: Path, index_str: str) -> int:
    existing = [p for p in out_dir.iterdir() if p.is_file() and re.match(rf"^{re.escape(index_str)}-\d+", p.stem)]
    if not existing:
        return 1
    numbers = []
    for p in existing:
        m = re.search(rf"^{re.escape(index_str)}-(\d+)", p.stem)
        if m:
            numbers.append(int(m.group(1)))
    return max(numbers) + 1 if numbers else 1


def download_task(record: dict, out_dir: Path, logger: logging.Logger) -> bool:
    submit_id = record["submit_id"]
    index_str = record["index"]

    tmp_dir = out_dir / ".tmp" / submit_id
    tmp_dir.mkdir(parents=True, exist_ok=True)

    start_time = time.time()
    while True:
        elapsed = time.time() - start_time
        cmd = [DREAMINA_CMD, "query_result", f"--submit_id={submit_id}", f"--download_dir={tmp_dir}"]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        gen_status = extract_field(output, "gen_status")
        fail_reason = extract_field(output, "fail_reason")

        logger.debug(f"[{index_str}] query_result | status: {gen_status} | elapsed: {int(elapsed)}s")

        if gen_status == "success":
            downloaded_files = [p for p in tmp_dir.iterdir() if p.is_file()]
            if not downloaded_files:
                logger.error(f"[{index_str}] 下载目录为空 | submit_id: {submit_id}")
                return False

            counter = get_next_counter(out_dir, index_str)
            for src in sorted(downloaded_files):
                dest = out_dir / f"{index_str}-{counter}{src.suffix}"
                src.rename(dest)
                logger.info(f"[{index_str}] 保存图片: {dest.name}")
                counter += 1

            for p in tmp_dir.iterdir():
                if p.exists():
                    p.unlink()
            tmp_dir.rmdir()
            parent_tmp = out_dir / ".tmp"
            if parent_tmp.exists() and not any(parent_tmp.iterdir()):
                parent_tmp.rmdir()
            return True

        if gen_status == "fail":
            logger.error(f"[{index_str}] 任务失败 | submit_id: {submit_id} | 原因: {fail_reason or '未知'}")
            return False

        if elapsed >= MAX_POLL_SECONDS:
            logger.error(f"[{index_str}] 下载等待超时（>{MAX_POLL_SECONDS}s） | submit_id: {submit_id}")
            return False

        time.sleep(POLL_INTERVAL_SECONDS)


def main():
    args = parse_args()
    csv_path = Path(args.csv)
    out_dir = Path(args.out)
    script_dir = Path(__file__).parent.resolve()

    if not csv_path.exists():
        print(f"CSV 文件不存在: {csv_path}")
        sys.exit(1)

    logger = setup_logging(out_dir)
    logger.info("=" * 40)
    logger.info("批量生图任务开始")
    logger.info(f"CSV: {csv_path}")
    logger.info(f"输出目录: {out_dir}")

    rows = read_csv(csv_path, logger)

    if args.indices:
        allowed = {s.strip() for s in args.indices.split(",") if s.strip()}
        rows = [r for r in rows if r["index"] in allowed]
        logger.info(f"按 --indices 过滤后，将执行 {len(rows)} 条 Prompt")

    refs = scan_references(script_dir, logger)

    logger.info("=" * 40)
    logger.info("【阶段 1】提交任务")
    submit_records = []
    for row in rows:
        matched_images = match_references(row["full_prompt"], refs)
        record = submit_task(row, matched_images, logger)
        if record and record.get("submit_id") and record.get("gen_status") != "fail":
            submit_records.append(record)

    logger.info(f"提交阶段完成 | 成功: {len(submit_records)} / 总计: {len(rows)}")

    logger.info("=" * 40)
    logger.info("【阶段 2】下载结果")
    success_count = 0
    fail_count = 0
    for record in submit_records:
        ok = download_task(record, out_dir, logger)
        if ok:
            success_count += 1
        else:
            fail_count += 1

    logger.info("=" * 40)
    logger.info(f"全部完成 | 下载成功: {success_count} | 下载失败: {fail_count} | 提交失败: {len(rows) - len(submit_records)}")


if __name__ == "__main__":
    main()
