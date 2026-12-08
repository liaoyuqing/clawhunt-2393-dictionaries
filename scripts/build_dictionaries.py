"""从 data/dictionaries.yaml 生成 artifacts/ 下的 xlsx、md、json。

用法：
  python scripts/build_dictionaries.py           # 生成/覆盖 artifacts/
  python scripts/build_dictionaries.py --check   # 生成到临时目录，只与 artifacts/ 比对，不改产物

退出码：0 成功；1 生成或比对失败；2 参数错误（argparse）。
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dictlib as dl  # noqa: E402


def _print_build(written: dict[str, Path]) -> None:
    for key in sorted(written):
        path = written[key]
        print(f"[WRITE] {path.relative_to(dl.PROJECT_ROOT)}  {path.stat().st_size} 字节")


def _check(dist_dir: Path) -> int:
    src = dl.load_source()
    with tempfile.TemporaryDirectory(prefix="dict-regen-") as tmp:
        tmp_dir = Path(tmp)
        dl.build(dl.SOURCE_PATH, tmp_dir)
        fresh = dl.artifacts(tmp_dir)
        committed = dl.artifacts(dist_dir)

        problems: list[str] = []
        for name in ("budget_tiers.md", "budget_tiers.xlsx", "time_windows.md", "time_windows.xlsx"):
            found = dl.diff_tables(fresh[name], committed[name])
            if found:
                problems.extend(f"{name}: {item}" for item in found)
            else:
                print(f"[IDENTICAL] {name}  单元格逐项一致")

        if fresh["dictionaries.json"] != dl.json_payload(src):
            problems.append("dictionaries.json: 与数据源渲染结果不一致")
        else:
            print("[IDENTICAL] dictionaries.json  与数据源渲染结果一致")

        # 字节级复现：产物固定了 docProps 时间戳与 zip 条目 mtime，重生成应逐字节相同
        for name in ("budget_tiers.md", "budget_tiers.xlsx", "time_windows.md",
                     "time_windows.xlsx", "dictionaries.json"):
            want = dl.sha256_file(tmp_dir / name)
            got = dl.sha256_file(dist_dir / name)
            if want != got:
                problems.append(f"{name}: sha256 不一致（重生成 {want[:16]}… ≠ 仓库 {got[:16]}…）")
            else:
                print(f"[SHA256] {name}  {want}  与重生成产物逐字节相同")

    if problems:
        print("\n[DRIFT] artifacts/ 不是数据源的最新产物：")
        for problem in problems:
            print(f"  - {problem}")
        print("处理：python scripts/build_dictionaries.py 重新生成后提交。")
        return 1
    print("\nRESULT: PASS（artifacts/ 与数据源一致，可复现）")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成预算分档 / 时间窗口字典（xlsx + md + json）")
    parser.add_argument("--source", default=str(dl.SOURCE_PATH), help="数据源 YAML 路径")
    parser.add_argument("--dist", default=str(dl.DIST_DIR), help="产物输出目录")
    parser.add_argument("--check", action="store_true", help="只校验 artifacts/ 是否为数据源的最新产物")
    args = parser.parse_args(argv)

    dist_dir = Path(args.dist)
    if args.check:
        return _check(dist_dir)

    written = dl.build(args.source, dist_dir)
    _print_build(written)
    src = dl.load_source(args.source)
    for group in (dl.BUDGET, dl.TIME):
        print(f"[OK] {dl.GROUP_TITLES[group]}：{len(dl.items(src, group))} 条")
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())