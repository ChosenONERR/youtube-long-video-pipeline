#!/usr/bin/env python3
"""
批量 Dreamina 生视频脚本（jimeng-cli 版）
支持：文生视频、图生视频(1张首帧)、全能参考视频
流程：先全面校验 CSV，再全部提交，最后统一下载轮询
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
DEFAULT_MODEL_VERSION = "seedance2.0fast"
DEFAULT_RATIO = "16:9"
DEFAULT_DURATION = 5
DEFAULT_VIDEO_RESOLUTION = "720p"
POLL_INTERVAL_SECONDS = 300
MAX_POLL_SECONDS = 36000
SUBMIT_RETRY_COUNT = 1
SUBMIT_RETRY_DELAY_SECONDS = 10

# 支持的枚举值（仅用于校验和注释参考）
# ratio: 1:1, 3:4, 16:9, 4:3, 9:16, 21:9
# model_version: seedance2.0, seedance2.0fast, seedance2.0_vip, seedance2.0fast_vip
# video_resolution: 720p
# duration: 4-15
# ======================================


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="批量 Dreamina 生视频脚本")
    parser.add_argument("--csv", required=True, help="含视频 Prompt 的 CSV 文件路径")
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

    logger = logging.getLogger("batch_generate_video")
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


def read_csv(csv_path: Path, logger: logging.Logger) -> tuple[list[dict], list[str]]:
    raw_bytes = csv_path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb2312", "gb18030"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        logger.error("CSV 文件编码无法识别，请保存为 UTF-8 或 GBK")
        sys.exit(1)

    stream = io.StringIO(text, newline="")
    reader = csv.DictReader(stream)
    headers = set(reader.fieldnames or [])
    required = {"序号", "文生视频提示词", "图生视频提示词", "图生视频参考路径", "全能参考提示词", "全能参考路径", "视频时长"}
    if not required.issubset(headers):
        missing = required - headers
        logger.error(f"CSV 表头缺少必填列: {missing}")
        sys.exit(1)

    rows = []
    seen_indices = set()
    errors = []

    for row in reader:
        index_str = row.get("序号", "").strip()
        text_prompt = row.get("文生视频提示词", "").strip()
        image_prompt = row.get("图生视频提示词", "").strip()
        image_ref_path = row.get("图生视频参考路径", "").strip()
        multi_prompt = row.get("全能参考提示词", "").strip()
        multi_ref_path = row.get("全能参考路径", "").strip()
        duration_str = row.get("视频时长", "").strip()

        if not index_str:
            continue

        if index_str in seen_indices:
            errors.append(f"序号重复: {index_str}")
        seen_indices.add(index_str)

        has_text = bool(text_prompt)
        has_image = bool(image_prompt)
        has_multi = bool(multi_prompt)
        types_active = sum([has_text, has_image, has_multi])

        if types_active == 0:
            errors.append(f"[{index_str}] 未填写任何视频提示词（文生/图生/全能至少填一个）")
        elif types_active > 1:
            errors.append(f"[{index_str}] 同时填写了多种视频提示词，只能填一种")

        if has_image:
            p = Path(image_ref_path)
            if not p.exists() or not p.is_dir():
                errors.append(f"[{index_str}] 图生视频参考路径不存在或不是文件夹: {image_ref_path}")

        if has_multi:
            p = Path(multi_ref_path)
            if not p.exists() or not p.is_dir():
                errors.append(f"[{index_str}] 全能参考路径不存在或不是文件夹: {multi_ref_path}")

        duration = DEFAULT_DURATION
        if duration_str:
            try:
                duration = int(duration_str)
            except ValueError:
                errors.append(f"[{index_str}] 视频时长格式错误: {duration_str}")

        video_type = ""
        prompt = ""
        ref_dir = ""
        if has_text:
            video_type = "text2video"
            prompt = text_prompt
        elif has_image:
            video_type = "image2video"
            prompt = image_prompt
            ref_dir = image_ref_path
        elif has_multi:
            video_type = "multimodal2video"
            prompt = multi_prompt
            ref_dir = multi_ref_path

        rows.append({
            "index": index_str,
            "type": video_type,
            "prompt": prompt,
            "ref_dir": ref_dir,
            "duration": duration,
        })

    return rows, errors


def scan_references(ref_dir: Path, logger: logging.Logger) -> list[tuple[str, Path]]:
    if not ref_dir.exists() or not ref_dir.is_dir():
        logger.info(f"参考路径不存在: {ref_dir}，按无参考处理")
        return []

    refs = []
    for p in ref_dir.iterdir():
        if p.is_file():
            refs.append((p.stem, p))

    logger.info(f"扫描到 {len(refs)} 个参考文件: {ref_dir}")
    return refs


def match_references(prompt: str, refs: list[tuple[str, Path]]) -> list[Path]:
    matched = []
    for name, path in refs:
        if name in prompt:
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


def submit_task(row: dict, images: list[Path], logger: logging.Logger, model_version: str = DEFAULT_MODEL_VERSION) -> dict | None:
    video_type = row["type"]
    prompt = row["prompt"]
    duration = row["duration"]

    cmd = [DREAMINA_CMD, video_type]

    if video_type == "text2video":
        cmd.extend(["--prompt", prompt])
        cmd.extend(["--ratio", DEFAULT_RATIO])
    elif video_type == "image2video":
        if len(images) > 1:
            logger.error(f"[{row['index']}] 图生视频匹配到 {len(images)} 张参考图，但只支持1张首帧，请修改参考图文件名或提示词后重试")
            sys.exit(1)
        if images:
            cmd.extend(["--image", str(images[0])])
        cmd.extend(["--prompt", prompt])
    elif video_type == "multimodal2video":
        for img in images:
            cmd.extend(["--image", str(img)])
        cmd.extend(["--prompt", prompt])
        cmd.extend(["--ratio", DEFAULT_RATIO])

    cmd.extend(["--duration", str(duration)])
    cmd.extend(["--video_resolution", DEFAULT_VIDEO_RESOLUTION])
    cmd.extend(["--model_version", model_version])

    logger.info(f"[{row['index']}] 提交任务 | 类型: {video_type} | 参考: {len(images)} 个")
    logger.debug(f"命令: {' '.join(cmd)}")

    for attempt in range(SUBMIT_RETRY_COUNT + 1):
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        submit_id = extract_field(output, "submit_id")
        gen_status = extract_field(output, "gen_status")
        fail_reason = extract_field(output, "fail_reason")

        record = {
            "index": row["index"],
            "type": video_type,
            "prompt": prompt,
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
            logger.error(f"[{row['index']}] 提交最终失败，跳过")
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
                logger.info(f"[{index_str}] 保存视频: {dest.name}")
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
    logger.info("批量生视频任务开始")
    logger.info(f"CSV: {csv_path}")
    logger.info(f"输出目录: {out_dir}")

    rows, errors = read_csv(csv_path, logger)

    if errors:
        logger.error("=" * 40)
        logger.error("CSV 校验失败，发现以下错误：")
        for err in errors:
            logger.error(f"  - {err}")
        logger.error("=" * 40)
        sys.exit(1)

    if args.indices:
        allowed = {s.strip() for s in args.indices.split(",") if s.strip()}
        rows = [r for r in rows if r["index"] in allowed]
        logger.info(f"按 --indices 过滤后，将执行 {len(rows)} 条 Prompt")

    logger.info(f"共读取 {len(rows)} 条有效 Prompt")
    logger.info("=" * 40)

    logger.info("【阶段 1】提交任务")
    submit_records = []
    for i, row in enumerate(rows):
        if row["type"] in ("image2video", "multimodal2video") and row["ref_dir"]:
            refs = scan_references(Path(row["ref_dir"]), logger)
            matched_images = match_references(row["prompt"], refs)
        else:
            matched_images = []

        model_version = DEFAULT_MODEL_VERSION if i == 0 else "seedance2.0fast_vip"
        record = submit_task(row, matched_images, logger, model_version)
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
