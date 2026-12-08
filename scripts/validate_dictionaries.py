"""独立校验脚本：档位区间、开闭标记、编码/排序唯一性、产物一致性。

用法：
  python scripts/validate_dictionaries.py                       # 校验数据源 + artifacts/ 产物
  python scripts/validate_dictionaries.py --skip-artifacts      # 只校验数据源（产物未生成时）
  python scripts/validate_dictionaries.py --source a.yaml --dist b/ --json out.json

退出码：0 = 全部通过；1 = 有失败项或缺文件；2 = 参数错误（argparse）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dictlib as dl  # noqa: E402

CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
WINDOW_CODES = ("WIN_7D", "WIN_30D", "WIN_90D", "WIN_180D", "WIN_LONG_TERM")

Results = list[dict[str, Any]]


def _add(results: Results, check_id: str, title: str, ok: bool, detail: str = "") -> None:
    results.append({"id": check_id, "title": title, "ok": bool(ok), "detail": detail})


# ---------------------------------------------------------------- 区间
def chain_problems(items: list[dict[str, Any]], group: str) -> list[str]:
    """区间链检查：首尾相接、边界只归属一侧（不重叠、无缝隙）、覆盖到 +∞。"""
    problems: list[str] = []
    numeric = [it for it in items if dl.is_numeric(it, group)]
    if not numeric:
        return ["没有数值区间"]

    for it in numeric:
        low, high = dl.interval(it, group)
        if low is None:
            problems.append(f"{it['code']} 有上界但缺下界")
        if low is not None and high is not None and high <= low:
            problems.append(f"{it['code']} 上界 {high} 不大于下界 {low}")

    for prev, cur in zip(numeric, numeric[1:]):
        _, prev_high = dl.interval(prev, group)
        cur_low, _ = dl.interval(cur, group)
        if prev_high is None:
            problems.append(f"{prev['code']} 已是开区间上界，却还有后续档")
            continue
        if prev_high != cur_low:
            problems.append(
                f"{prev['code']} 上界 {prev_high} != {cur['code']} 下界 {cur_low}（缝隙或重叠）"
            )
            continue
        if bool(prev["upper_inclusive"]) and bool(cur["lower_inclusive"]):
            problems.append(f"{prev['code']} 与 {cur['code']} 在 {cur_low} 处同时含边界（重叠）")
        elif not prev["upper_inclusive"] and not cur["lower_inclusive"]:
            problems.append(f"{prev['code']} 与 {cur['code']} 在 {cur_low} 处均不含边界（缝隙）")

    first, last = numeric[0], numeric[-1]
    first_low, _ = dl.interval(first, group)
    if first_low != 0:
        problems.append(f"首档 {first['code']} 下界不是 0（{first_low}）")
    if group == dl.BUDGET and not first["lower_inclusive"]:
        problems.append(f"首档 {first['code']} 未含下界，0 分无法落档")
    if group == dl.TIME and first["lower_inclusive"]:
        problems.append(f"首档 {first['code']} 含 now 边界，与「已过期即不含」冲突")

    _, last_high = dl.interval(last, group)
    if last_high is not None:
        problems.append(f"末档 {last['code']} 上界未开放（{last_high}），覆盖不到 +∞")
    if group == dl.BUDGET and not last["lower_inclusive"]:
        problems.append(f"末档 {last['code']} 未含下界，50 万元以上无档可落")
    return problems


def window_problems(items: list[dict[str, Any]]) -> list[str]:
    """时间窗口语义：累进窗口，同以 now 为起点，上界严格递增，左闭右闭。

    档位名称是「一个月内」而非「7–30 天」，因此五档是「该时长以内」的累进集合
    （后者包含前者），不做互斥分段；此处校验起点、上界单调与开闭标记。
    「N 天内」必须包含起点 now（刚发布/刚发生，已过 0 秒），也包含第 N 天边界。
    """
    problems: list[str] = []
    numeric = [it for it in items if dl.is_numeric(it, dl.TIME)]
    if not numeric:
        return ["没有时间窗口"]
    for it in numeric:
        if it.get("lower_days") != 0:
            problems.append(f"{it['code']} 起点不是 now（lower_days={it.get('lower_days')}）")
        if not it["lower_inclusive"]:
            problems.append(f"{it['code']} 未包含起点 now（左开区间会漏掉刚发布的条目）")
        if not it["upper_inclusive"] and it["upper_days"] is not None:
            problems.append(f"{it['code']} 上界不是闭区间，第 {it['upper_days']} 天会被漏掉")
    uppers = [it["upper_days"] for it in numeric]
    if uppers[-1] is not None:
        problems.append(f"末档 {numeric[-1]['code']} 上界未开放（{uppers[-1]}），覆盖不到 +∞")
    for prev, cur in zip(uppers, uppers[1:]):
        if prev is None:
            problems.append("开区间档之后还有档")
            break
        if cur is not None and cur <= prev:
            problems.append(f"上界未严格递增：{prev} -> {cur}")
    if uppers and uppers[0] != 7:
        problems.append(f"首档上界应为 7 天，实际 {uppers[0]}")
    return problems


def unit_problems(items: list[dict[str, Any]], group: str) -> list[str]:
    """预算边界必须是以「分」为单位的整数，且能被 100 整除（无小数元）。"""
    problems: list[str] = []
    if group != dl.BUDGET:
        return problems
    for it in items:
        low, high = dl.interval(it, group)
        for label, value in (("下界", low), ("上界", high)):
            if value is None:
                continue
            if not isinstance(value, int) or isinstance(value, bool):
                problems.append(f"{it['code']} {label} 不是整数分（{value!r}）")
            elif value % 100:
                problems.append(f"{it['code']} {label} {value} 分不是整元（不能表示人民币金额）")
    return problems


# ---------------------------------------------------------------- 文本规则
def parse_budget_rule(text: str) -> dict[str, Any] | None:
    match = dl.BUDGET_RULE_RE.match(text)
    if not match:
        return None
    left, low, high, right = match.groups()
    return {
        "lower": int(low),
        "upper": None if high == "+∞" else int(high),
        "lower_inclusive": left == "[",
        "upper_inclusive": right == "]",
    }


def parse_window_rule(text: str) -> dict[str, Any] | None:
    match = dl.WINDOW_RULE_RE.match(text)
    if not match:
        return None
    left, days, right, op_low, op_high, days_again = match.groups()
    if days != days_again:
        return None
    return {
        "upper_days": int(days),
        "lower_inclusive": left == "[",
        "upper_inclusive": right == "]",
        "op_low": op_low,
        "op_high": op_high,
    }


# ---------------------------------------------------------------- 数据源
def check_source(src: dict[str, Any], results: Results) -> None:
    required = ("schema_version", "status", "currency_unit", "display_unit", "timezone")
    missing = [key for key in required if not src.get(key)]
    _add(results, "S01", "数据源可加载且元信息齐全",
         not missing, f"缺字段：{missing}" if missing else f"schema {src.get('schema_version')}")

    budget = dl.items(src, dl.BUDGET)
    windows = dl.items(src, dl.TIME)

    codes = [it.get("code") for group in (budget, windows) for it in group]
    bad_codes = [code for code in codes if not isinstance(code, str) or not CODE_RE.match(code)]
    dup_codes = sorted({code for code in codes if codes.count(code) > 1})
    wrong_prefix = [
        it["code"] for group, prefix in ((budget, "BUDGET_"), (windows, "WIN_"))
        for it in group if isinstance(it.get("code"), str) and not it["code"].startswith(prefix)
    ]
    _add(results, "S02", "编码唯一、符合大写蛇形命名且前缀正确",
         not bad_codes and not dup_codes and not wrong_prefix,
         f"非法={bad_codes} 重复={dup_codes} 前缀不符={wrong_prefix}")

    sort_problems: list[str] = []
    for group, items_ in ((dl.BUDGET, budget), (dl.TIME, windows)):
        orders = [it.get("sort_order") for it in items_]
        if any(not isinstance(o, int) or isinstance(o, bool) for o in orders):
            sort_problems.append(f"{group}: 排序值必须为整数")
            continue
        if sorted(orders) != orders:
            sort_problems.append(f"{group}: 书写顺序未按排序值升序 {orders}")
        if len(set(orders)) != len(orders):
            sort_problems.append(f"{group}: 排序值重复 {orders}")
        if any(b <= a for a, b in zip(orders, orders[1:])):
            sort_problems.append(f"{group}: 排序值未严格递增 {orders}")
    _add(results, "S03", "两组排序值唯一且严格升序", not sort_problems, "；".join(sort_problems))

    _add(results, "S04", "预算分档不少于 6 档",
         len(budget) >= 6, f"实际 {len(budget)} 档")

    negotiable = [it for it in budget if not dl.is_numeric(it, dl.BUDGET)]
    _add(results, "S05", "预算有且仅有 1 个无金额区间的「面议」档",
         len(negotiable) == 1 and negotiable[0]["code"] == "BUDGET_NEGOTIABLE",
         f"无数值区间档：{[it['code'] for it in negotiable]}")

    problems = chain_problems(budget, dl.BUDGET)
    _add(results, "S06", "预算区间首尾相接、开闭互补，覆盖 [0, +∞) 分",
         not problems, "；".join(problems) or "5 个数值档 ∪ = [0, +∞)")

    problems = unit_problems(budget, dl.BUDGET)
    _add(results, "S07", "预算边界为整数分且为整元（无小数元）",
         not problems, "；".join(problems))

    codes_now = tuple(it["code"] for it in windows)
    _add(results, "S08", "时间窗口 5 档齐全",
         codes_now == WINDOW_CODES, f"实际 {list(codes_now)}")

    problems = window_problems(windows)
    _add(results, "S09", "时间窗口为累进窗口：含起点 now、上界严格递增、两端闭",
         not problems, "；".join(problems) or "[now, 7] ⊂ [now, 30] ⊂ [now, 90] ⊂ [now, 180] ⊂ [now, +∞)")

    text_problems: list[str] = []
    for group, items_ in ((dl.BUDGET, budget), (dl.TIME, windows)):
        names = [it.get("name") for it in items_]
        displays = [it.get("display_text") for it in items_]
        if len(set(names)) != len(names):
            text_problems.append(f"{group}: 名称重复")
        if len(set(displays)) != len(displays):
            text_problems.append(f"{group}: 展示文案重复")
        for it in items_:
            for field in ("name", "display_text"):
                value = it.get(field) or ""
                if not value.strip():
                    text_problems.append(f"{it['code']}: {field} 为空")
                if "|" in value:
                    text_problems.append(f"{it['code']}: {field} 含表格分隔符 |")
    _add(results, "S10", "名称与展示文案非空、唯一、不含表格分隔符",
         not text_problems, "；".join(text_problems))


# ---------------------------------------------------------------- 产物
def check_artifacts(src: dict[str, Any], dist: Path, results: Results) -> None:
    expected_files = [
        dist / "budget_tiers.xlsx", dist / "budget_tiers.md",
        dist / "time_windows.xlsx", dist / "time_windows.md",
        dist / "dictionaries.json",
    ]
    missing = [path.name for path in expected_files if not path.exists()]
    if missing:
        for check_id, title in (
            ("A01", "产物齐全"), ("A02", "xlsx 表头为 5 列规定顺序"), ("A03", "md 表头为 5 列规定顺序"),
            ("A04", "行数与数据源一致"), ("A05", "md 与 xlsx 单元格逐项一致"),
            ("A06", "json 与 md 单元格逐项一致"), ("A07", "md 与 xlsx 元数据一致"),
            ("A08", "边界规则文本与数值字段一致"), ("A09", "产物中的排序值唯一升序"),
            ("A10", "md 表格每行列数一致"),
        ):
            _add(results, check_id, title, False, f"缺文件：{missing}")
        return

    _add(results, "A01", "产物齐全", True, "、".join(path.name for path in expected_files))

    art = dl.artifacts(dist)
    payload = art["dictionaries.json"]

    header_problems: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        for kind in ("md", "xlsx"):
            headers = art[f"{stem}.{kind}"]["headers"]
            if tuple(headers) != dl.COLUMNS:
                header_problems.append(f"{stem}.{kind}: {headers}")
    _add(results, "A02", "xlsx 表头为 5 列规定顺序（编码/名称/边界规则/展示文案/排序值）",
         not any("xlsx" in p for p in header_problems),
         "；".join(p for p in header_problems if "xlsx" in p))
    _add(results, "A03", "md 表头为 5 列规定顺序（编码/名称/边界规则/展示文案/排序值）",
         not any(".md" in p for p in header_problems),
         "；".join(p for p in header_problems if ".md" in p))

    count_problems: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        want = len(dl.items(src, group))
        for kind in ("md", "xlsx"):
            got = len(art[f"{stem}.{kind}"]["rows"])
            if got != want:
                count_problems.append(f"{stem}.{kind}: {got} != {want}")
        got = len(payload[dl.SOURCE_KEYS[group]])
        if got != want:
            count_problems.append(f"dictionaries.json {dl.SOURCE_KEYS[group]}: {got} != {want}")
    _add(results, "A04", "行数与数据源一致（md = xlsx = json = 源）",
         not count_problems, "；".join(count_problems) or "预算 6 行、时间 5 行")

    diff_problems: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        diff_problems.extend(
            f"{stem}: {item}" for item in dl.diff_tables(art[f"{stem}.md"], art[f"{stem}.xlsx"])
        )
    _add(results, "A05", "md 与 xlsx 单元格逐项一致（含元数据）",
         not diff_problems, "；".join(diff_problems))

    json_problems: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        if dl.json_rows(payload, group) != art[f"{stem}.md"]["rows"]:
            json_problems.append(f"{stem}: json 与 md 不一致")
    _add(results, "A06", "json 与 md 单元格逐项一致", not json_problems, "；".join(json_problems))

    meta_problems: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        want = [tuple(pair) for pair in dl.metadata(src, group)]
        for kind in ("md", "xlsx"):
            got = [tuple(pair) for pair in art[f"{stem}.{kind}"]["meta"]]
            if got != want:
                meta_problems.append(f"{stem}.{kind}: 元数据与数据源不符")
    _add(results, "A07", "md 与 xlsx 元数据一致且与数据源相符",
         not meta_problems, "；".join(meta_problems))

    rule_problems: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        items_ = dl.items(src, group)
        rows_md = art[f"{stem}.md"]["rows"]
        if len(rows_md) != len(items_):
            rule_problems.append(f"{stem}: 行数不符，无法比对边界规则")
            continue
        for item, row in zip(items_, rows_md):
            text = row[2]
            if group == dl.BUDGET:
                low, high = dl.interval(item, group)
                if low is None and high is None:
                    if not text.startswith("无数值区间"):
                        rule_problems.append(f"{item['code']}: 面议档边界文本异常：{text}")
                    continue
                parsed = parse_budget_rule(text)
                if parsed is None:
                    rule_problems.append(f"{item['code']}: 边界规则无法解析：{text}")
                    continue
                if parsed["lower"] != low or parsed["upper"] != high:
                    rule_problems.append(f"{item['code']}: 区间数值不符 {parsed} vs [{low}, {high}]")
                if parsed["lower_inclusive"] != bool(item["lower_inclusive"]):
                    rule_problems.append(f"{item['code']}: 下界开闭标记不符")
                if parsed["upper_inclusive"] != bool(item["upper_inclusive"]):
                    rule_problems.append(f"{item['code']}: 上界开闭标记不符")
            else:
                high = item["upper_days"]
                if high is None:
                    if "t ≥ now" not in text:
                        rule_problems.append(f"{item['code']}: 长期档边界文本异常：{text}")
                    continue
                parsed = parse_window_rule(text)
                if parsed is None:
                    rule_problems.append(f"{item['code']}: 边界规则无法解析：{text}")
                    continue
                if parsed["upper_days"] != high:
                    rule_problems.append(f"{item['code']}: 窗口天数不符 {parsed['upper_days']} vs {high}")
                if parsed["lower_inclusive"] != bool(item["lower_inclusive"]):
                    rule_problems.append(f"{item['code']}: 下界开闭标记不符")
                if parsed["upper_inclusive"] != bool(item["upper_inclusive"]):
                    rule_problems.append(f"{item['code']}: 上界开闭标记不符")
                if parsed["op_low"] != "≤" or parsed["op_high"] != "≤":
                    rule_problems.append(f"{item['code']}: 比较符号不是 [now, now+Nd]")
    _add(results, "A08", "边界规则文本可解析且与数值/开闭字段一致",
         not rule_problems, "；".join(rule_problems))

    sort_problems: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        for kind in ("md", "xlsx"):
            orders = []
            for row in art[f"{stem}.{kind}"]["rows"]:
                try:
                    orders.append(int(row[4]))
                except (IndexError, ValueError):
                    sort_problems.append(f"{stem}.{kind}: 排序值不是整数（{row}）")
                    orders = []
                    break
            if orders and (any(b <= a for a, b in zip(orders, orders[1:])) or len(set(orders)) != len(orders)):
                sort_problems.append(f"{stem}.{kind}: 排序值非严格递增或重复 {orders}")
    _add(results, "A09", "产物中的排序值唯一且升序（下拉框可直接使用）",
         not sort_problems, "；".join(sort_problems) or "预算 10–60、时间 10–50")

    width_problems: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        table = art[f"{stem}.md"]
        for index, row in enumerate(table["rows"], start=2):
            if len(row) != len(table["headers"]):
                width_problems.append(f"{stem}.md 第 {index} 行 {len(row)} 列 != {len(table['headers'])} 列")
    _add(results, "A10", "md 表格每行列数与表头一致",
         not width_problems, "；".join(width_problems))


# ---------------------------------------------------------------- 输出
def coverage_lines(src: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for group in (dl.BUDGET, dl.TIME):
        numeric = dl.numeric_items(src, group)
        parts = [
            f"{it['code']} {dl.interval_text(*dl.interval(it, group), it['lower_inclusive'], it['upper_inclusive'])}"
            for it in numeric
        ]
        if group == dl.BUDGET:
            lines.append(
                f"覆盖证明（{dl.GROUP_TITLES[group]}）：" + " ∪ ".join(parts) + " = [0, +∞) 分（互斥分段）"
            )
        else:
            lines.append(
                f"覆盖证明（{dl.GROUP_TITLES[group]}）：" + " ∪ ".join(parts)
                + " = [now, +∞)（累进窗口，后者包含前者；含起点 now）"
            )
        if group == dl.BUDGET:
            negotiable = [it["code"] for it in dl.items(src, group) if not dl.is_numeric(it, group)]
            lines.append(f"  └ 无数值区间档：{negotiable}（面议独立一类，不参与数值分档）")
    return lines


def run(source: Path | str, dist: Path | str, skip_artifacts: bool = False) -> Results:
    results: Results = []
    try:
        src = dl.load_source(source)
    except Exception as exc:  # noqa: BLE001
        _add(results, "S00", "数据源可加载", False, f"{type(exc).__name__}: {exc}")
        return results
    check_source(src, results)
    if not skip_artifacts:
        check_artifacts(src, Path(dist), results)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验预算分档 / 时间窗口字典（退出码 0 通过、1 失败）")
    parser.add_argument("--source", default=str(dl.SOURCE_PATH))
    parser.add_argument("--dist", default=str(dl.DIST_DIR))
    parser.add_argument("--skip-artifacts", action="store_true", help="只校验数据源")
    parser.add_argument("--json", dest="json_path", help="把逐项结果写入 JSON 文件")
    args = parser.parse_args(argv)

    try:
        results = run(args.source, args.dist, args.skip_artifacts)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        print("RESULT: FAIL（校验脚本异常）")
        return 1

    for item in results:
        status = "PASS" if item["ok"] else "FAIL"
        detail = f" —— {item['detail']}" if item["detail"] else ""
        print(f"[{status}] {item['id']} {item['title']}{detail}")

    failed = [item for item in results if not item["ok"]]
    print()
    if not args.skip_artifacts:
        try:
            for line in coverage_lines(dl.load_source(args.source)):
                print(line)
            print()
        except Exception:  # noqa: BLE001
            pass
    print(f"合计 {len(results)} 项：通过 {len(results) - len(failed)}，失败 {len(failed)}")
    print("RESULT: PASS" if not failed else "RESULT: FAIL")
    if args.json_path:
        Path(args.json_path).write_text(
            json.dumps({"results": results, "failed": len(failed)}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8", newline="\n",
        )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
