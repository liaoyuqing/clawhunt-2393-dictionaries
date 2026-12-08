"""打印产物统计并输出机器可读证据（docs/evidence/artifacts.txt 的来源）。

对每组字典打印：md 表头/行数、xlsx 工作表/行数、json 条目数、文件字节数与 sha256 前 12 位。
退出码 0 一律成功（只做统计），1 产物缺失。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dictlib as dl  # noqa: E402


def sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def main() -> int:
    missing = 0
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        md_path = dl.DIST_DIR / f"{stem}.md"
        xlsx_path = dl.DIST_DIR / f"{stem}.xlsx"
        if not md_path.exists() or not xlsx_path.exists():
            print(f"[MISSING] {stem}.md / {stem}.xlsx")
            missing += 1
            continue
        md = dl.read_markdown(md_path)
        xlsx = dl.read_xlsx(xlsx_path)
        print(f"[{dl.GROUP_TITLES[group]}]")
        print(f"  data rows      : md={len(md['rows'])}  xlsx={len(xlsx['rows'])}")
        print(f"  md 表头        : {' | '.join(md['headers'])}")
        print(f"  xlsx 表头      : {' | '.join(xlsx['headers'])}")
        print(f"  md 元信息      : {len(md['meta'])} 条")
        print(f"  xlsx 工作表    : {'、'.join(['主表', '元数据'])}")
        print(f"  {stem}.md      : {md_path.stat().st_size} 字节  sha256={sha12(md_path)}")
        print(f"  {stem}.xlsx    : {xlsx_path.stat().st_size} 字节  sha256={sha12(xlsx_path)}")

    json_path = dl.DIST_DIR / "dictionaries.json"
    if json_path.exists():
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        print("[dictionaries.json]")
        print(f"  budget_tiers   : {len(payload['budget_tiers'])} 条")
        print(f"  time_windows   : {len(payload['time_windows'])} 条")
        print(f"  schema_version : {payload['schema_version']}")
        print(f"  {json_path.name} : {json_path.stat().st_size} 字节  sha256={sha12(json_path)}")
    else:
        print("[MISSING] dictionaries.json")
        missing += 1
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
