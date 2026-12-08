"""预算分档 / 时间窗口字典的公共库。

唯一数据源是 data/dictionaries.yaml；本模块把它渲染成
artifacts/*.xlsx、artifacts/*.md、artifacts/dictionaries.json，并提供读回、规则解析与
跨格式比对工具，供生成脚本（build_dictionaries.py）、校验脚本
（validate_dictionaries.py）和 pytest 共用。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = PROJECT_ROOT / "data" / "dictionaries.yaml"
DIST_DIR = PROJECT_ROOT / "artifacts"

BUDGET = "budget"
TIME = "time"

COLUMNS = ("编码", "名称", "边界规则", "展示文案", "排序值")
COLUMN_KEYS = ("code", "name", "boundary_rule", "display_text", "sort_order")

GROUP_TITLES = {BUDGET: "预算分档字典", TIME: "时间窗口字典"}
GROUP_FILES = {BUDGET: "budget_tiers", TIME: "time_windows"}
GROUP_PREFIX = {BUDGET: "BUDGET_", TIME: "WIN_"}
GROUP_SHEET = {BUDGET: "预算分档", TIME: "时间窗口"}
SOURCE_KEYS = {BUDGET: "budget_tiers", TIME: "time_windows"}

WAN_CENTS = 1_000_000
FIXED_TIMESTAMP = datetime(2026, 1, 1, 0, 0, 0)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
FIXED_ISO = "2026-01-01T00:00:00Z"
GENERATOR = "member-space dictionary generator"

#: 覆盖 core.xml 里的 dcterms:modified（openpyxl 保存时会写当前时刻）
CORE_MODIFIED_RE = re.compile(rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)")

#: "[0, 1000000) 分（…" / "[50000000, +∞) 分（…"
BUDGET_RULE_RE = re.compile(r"^([\[(])(\d+), (\d+|\+∞)([)\]]) 分（")
#: "[now, now+7d]：now ≤ t ≤ now+7×24h（…"
WINDOW_RULE_RE = re.compile(r"^([\[(])now, now\+(\d+)d([\])])：now (<|≤) t (≤|<) now\+(\d+)×24h")


# ---------------------------------------------------------------- 数据源
def load_source(path: Path | str = SOURCE_PATH) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError("数据源必须是 YAML 映射（key: value）")
    return data


def items(src: dict[str, Any], group: str) -> list[dict[str, Any]]:
    """按数据源书写顺序返回条目（不排序，排序值由校验脚本单独核对）。"""
    value = src.get(SOURCE_KEYS[group]) or []
    return [dict(it) for it in value]


def interval(item: dict[str, Any], group: str) -> tuple[int | None, int | None]:
    """条目在所属组坐标系中的 (下界, 上界)：预算为分，时间为天。"""
    if group == BUDGET:
        return item.get("lower_cents"), item.get("upper_cents")
    return item.get("lower_days"), item.get("upper_days")


def is_numeric(item: dict[str, Any], group: str) -> bool:
    low, high = interval(item, group)
    return low is not None or high is not None


def numeric_items(src: dict[str, Any], group: str) -> list[dict[str, Any]]:
    return [it for it in items(src, group) if is_numeric(it, group)]


# ---------------------------------------------------------------- 渲染
def yuan_text(cents: int) -> str:
    """把「分」渲染成展示用金额文本（优先万元）。"""
    if cents % WAN_CENTS == 0:
        wan = cents // WAN_CENTS
        return "0 元" if wan == 0 else f"{wan} 万元"
    yuan = cents / 100
    return f"{int(yuan)} 元" if yuan == int(yuan) else f"{yuan:.2f} 元"


def interval_text(low: int | None, high: int | None, lower_inclusive: bool, upper_inclusive: bool) -> str:
    left = "[" if lower_inclusive else "("
    right = ")" if high is None else ("]" if upper_inclusive else ")")
    low_txt = "-∞" if low is None else str(low)
    high_txt = "+∞" if high is None else str(high)
    return f"{left}{low_txt}, {high_txt}{right}"


def amount_cmp_text(low: int | None, high: int | None, lower_inclusive: bool, upper_inclusive: bool) -> str:
    if low is not None and high is not None:
        op_low = "≤" if lower_inclusive else "<"
        op_high = "≤" if upper_inclusive else "<"
        return f"{yuan_text(low)} {op_low} 金额 {op_high} {yuan_text(high)}"
    if high is None:
        return f"金额 {'≥' if lower_inclusive else '>'} {yuan_text(low)}"
    return f"金额 {'≤' if upper_inclusive else '<'} {yuan_text(high)}"


def budget_rule_text(tier: dict[str, Any]) -> str:
    low, high = tier.get("lower_cents"), tier.get("upper_cents")
    if low is None and high is None:
        return "无数值区间（面议，金额字段为空，不参与数值分档）"
    body = interval_text(low, high, bool(tier["lower_inclusive"]), bool(tier["upper_inclusive"]))
    return f"{body} 分（{amount_cmp_text(low, high, bool(tier['lower_inclusive']), bool(tier['upper_inclusive']))}）"


def window_rule_text(window: dict[str, Any]) -> str:
    high = window.get("upper_days")
    tz = "Asia/Shanghai"
    left = "[" if window["lower_inclusive"] else "("
    op_low = "≤" if window["lower_inclusive"] else "<"
    if high is None:
        op_start = "≥" if window["lower_inclusive"] else ">"
        return f"{left}now, +∞)：t {op_start} now（长期有效、无上限，{tz}）"
    right = "]" if window["upper_inclusive"] else ")"
    op_high = "≤" if window["upper_inclusive"] else "<"
    return (
        f"{left}now, now+{high}d{right}：now {op_low} t {op_high} now+{high}×24h"
        f"（含起点 now 与第 {high} 天边界，{tz}）"
    )


def rule_text(item: dict[str, Any], group: str) -> str:
    return budget_rule_text(item) if group == BUDGET else window_rule_text(item)


def rows(src: dict[str, Any], group: str) -> list[dict[str, Any]]:
    """渲染后的表格行（与 xlsx / md 的 5 列一一对应）。"""
    out: list[dict[str, Any]] = []
    for item in items(src, group):
        out.append(
            {
                "code": item["code"],
                "name": item["name"],
                "boundary_rule": rule_text(item, group),
                "display_text": item["display_text"],
                "sort_order": item["sort_order"],
            }
        )
    return out


def metadata(src: dict[str, Any], group: str) -> list[tuple[str, str]]:
    """md 顶部元信息 = xlsx「元数据」工作表（同一份，逐项一致）。"""
    numeric = numeric_items(src, group)
    orders = [it["sort_order"] for it in items(src, group)]
    order_range = f"{min(orders)}–{max(orders)}" if orders else "-"
    if group == BUDGET:
        cover = (
            f"{len(numeric)} 个数值区间首尾相接，并集 = [0, +∞) 分；"
            "另有「面议」1 类不参与数值分档"
        )
        unit_line = ("金额单位", f"分（1 元 = 100 分，1 万元 = {WAN_CENTS} 分）")
        tz_line = ("时区", "不适用（本字典无时间语义）")
    else:
        uppers = ["+∞" if it["upper_days"] is None else str(it["upper_days"]) for it in numeric]
        cover = (
            f"{len(numeric)} 个累进窗口同以 now 为起点，上界 {' < '.join(uppers)} 天严格递增，"
            "并集 = [now, +∞)（含起点）"
        )
        unit_line = ("时间单位", "天（1 天 = 24 小时，按绝对时长计算，不按日历日）")
        tz_line = ("时区", f"{src['timezone']}（UTC+8，无夏令时）")
    return [
        ("字典", f"{GROUP_TITLES[group]}（编码前缀 {GROUP_PREFIX[group]}）"),
        ("版本", f"{src['schema_version']}（{src['status']}）"),
        unit_line,
        ("覆盖", cover),
        tz_line,
        ("排序值", f"唯一且严格升序（{order_range}），可直接用于下拉框"),
        ("数据源", "data/dictionaries.yaml（唯一数据源，产物勿手改）"),
        ("重新生成", "python scripts/build_dictionaries.py"),
    ]


# ---------------------------------------------------------------- 产物写出
def write_markdown(src: dict[str, Any], group: str, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {GROUP_TITLES[group]}", "",
             "<!-- 由 scripts/build_dictionaries.py 从 data/dictionaries.yaml 生成，请勿手改 -->", ""]
    for key, value in metadata(src, group):
        lines.append(f"- {key}：{value}")
    lines.append("")
    lines.append("| " + " | ".join(COLUMNS) + " |")
    lines.append("| " + " | ".join(["---"] * len(COLUMNS)) + " |")
    for row in rows(src, group):
        lines.append("| " + " | ".join(str(row[key]) for key in COLUMN_KEYS) + " |")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return path


def write_xlsx(src: dict[str, Any], group: str, path: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = GROUP_SHEET[group]
    ws.append(list(COLUMNS))
    for row in rows(src, group):
        ws.append([row[key] for key in COLUMN_KEYS])

    header_fill = PatternFill("solid", fgColor="E8EEF7")
    for col in range(1, len(COLUMNS) + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for col, width in enumerate((22, 16, 86, 24, 10), start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(COLUMNS)):
        for cell in row:
            cell.alignment = Alignment(vertical="center", wrap_text=(cell.column == 3))
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{ws.max_row}"

    meta = wb.create_sheet("元数据")
    meta.append(("字段", "值"))
    for key, value in metadata(src, group):
        meta.append((key, value))
    for col in (1, 2):
        meta.cell(row=1, column=col).font = Font(bold=True)
        meta.cell(row=1, column=col).fill = header_fill
    meta.column_dimensions["A"].width = 14
    meta.column_dimensions["B"].width = 92
    for row in meta.iter_rows(min_row=2, max_row=meta.max_row, max_col=2):
        row[1].alignment = Alignment(vertical="center", wrap_text=True)

    wb.properties.creator = GENERATOR
    wb.properties.lastModifiedBy = GENERATOR
    wb.properties.title = GROUP_TITLES[group]
    wb.properties.created = FIXED_TIMESTAMP
    wb.properties.modified = FIXED_TIMESTAMP
    wb.save(path)
    normalize_zip(path)
    return path


def normalize_zip(path: Path) -> Path:
    """把 xlsx（本质是 zip）重打包，固定每个条目的时间戳与属性。

    openpyxl 保存时用当前时刻作为 zip 条目的 mtime，同一份数据两次生成会得到
    不同字节。这里按原顺序读回所有条目，用固定 date_time 与固定属性重写，
    使产物在相同数据源 + 相同依赖版本下字节级可复现。
    """
    import zipfile

    path = Path(path)
    with zipfile.ZipFile(path) as src:
        entries = []
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                # openpyxl 保存时把 modified 覆盖成当前时刻，这里一起钉死
                data = CORE_MODIFIED_RE.sub(
                    rb"\g<1>" + FIXED_ISO.encode("ascii") + rb"\g<2>", data
                )
            entries.append((info.filename, data))
    tmp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
        for name, data in entries:
            info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 0
            dst.writestr(info, data)
    tmp.replace(path)
    return path


def sha256_file(path: Path | str) -> str:
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def json_payload(src: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": src["schema_version"],
        "status": src["status"],
        "currency_unit": src["currency_unit"],
        "currency_note": src["currency_note"],
        "display_unit": src["display_unit"],
        "timezone": src["timezone"],
        "timezone_note": src["timezone_note"],
        "time_window_anchor": src["time_window_anchor"],
    }
    budget = []
    for tier in items(src, BUDGET):
        budget.append(
            {
                "code": tier["code"],
                "name": tier["name"],
                "boundary_rule": budget_rule_text(tier),
                "display_text": tier["display_text"],
                "sort_order": tier["sort_order"],
                "lower_cents": tier["lower_cents"],
                "upper_cents": tier["upper_cents"],
                "lower_inclusive": tier["lower_inclusive"],
                "upper_inclusive": tier["upper_inclusive"],
            }
        )
    windows = []
    for window in items(src, TIME):
        low, high = interval(window, TIME)
        windows.append(
            {
                "code": window["code"],
                "name": window["name"],
                "boundary_rule": window_rule_text(window),
                "display_text": window["display_text"],
                "sort_order": window["sort_order"],
                "lower_days": low,
                "upper_days": high,
                "window_days": None if high is None else high - (low or 0),
                "lower_inclusive": window["lower_inclusive"],
                "upper_inclusive": window["upper_inclusive"],
            }
        )
    payload["budget_tiers"] = budget
    payload["time_windows"] = windows
    return payload


def write_json(src: dict[str, Any], path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_payload(src), ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8", newline="\n")
    return path


def build(src_path: Path | str = SOURCE_PATH, dist_dir: Path | str = DIST_DIR) -> dict[str, Path]:
    src = load_source(src_path)
    dist_dir = Path(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for group in (BUDGET, TIME):
        stem = GROUP_FILES[group]
        written[f"{stem}.markdown"] = write_markdown(src, group, dist_dir / f"{stem}.md")
        written[f"{stem}.xlsx"] = write_xlsx(src, group, dist_dir / f"{stem}.xlsx")
    written["dictionaries.json"] = write_json(src, dist_dir / "dictionaries.json")
    return written


# ---------------------------------------------------------------- 读回与比对
def read_markdown(path: Path) -> dict[str, Any]:
    text = Path(path).read_text(encoding="utf-8")
    meta: list[tuple[str, str]] = []
    table: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not table and stripped.startswith("- ") and "：" in stripped:
            key, value = stripped[2:].split("：", 1)
            meta.append((key.strip(), value.strip()))
        elif stripped.startswith("|"):
            table.append(stripped)
    headers = [cell.strip() for cell in table[0].strip("|").split("|")] if table else []
    body = [[cell.strip() for cell in line.strip("|").split("|")] for line in table[2:]]
    return {"meta": meta, "headers": headers, "rows": body}


def read_xlsx(path: Path) -> dict[str, Any]:
    from openpyxl import load_workbook

    wb = load_workbook(Path(path), read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    values = [list(row) for row in ws.iter_rows(values_only=True)]
    headers = ["" if v is None else str(v) for v in (values[0] if values else [])]
    body = [[("" if v is None else str(v)) for v in row] for row in values[1:]]
    meta: list[tuple[str, str]] = []
    if "元数据" in wb.sheetnames:
        for row in wb["元数据"].iter_rows(min_row=2, values_only=True):
            if row and row[0] is not None:
                meta.append((str(row[0]), str(row[1])))
    wb.close()
    return {"meta": meta, "headers": headers, "rows": body}


def artifacts(dist_dir: Path | str = DIST_DIR) -> dict[str, dict[str, Any]]:
    """读取 artifacts/ 下的四份表格产物与 json，返回统一结构。"""
    dist_dir = Path(dist_dir)
    out: dict[str, dict[str, Any]] = {}
    for group in (BUDGET, TIME):
        stem = GROUP_FILES[group]
        out[f"{stem}.md"] = read_markdown(dist_dir / f"{stem}.md")
        out[f"{stem}.xlsx"] = read_xlsx(dist_dir / f"{stem}.xlsx")
    out["dictionaries.json"] = json.loads((dist_dir / "dictionaries.json").read_text(encoding="utf-8"))
    return out


def json_rows(payload: dict[str, Any], group: str) -> list[list[str]]:
    key = SOURCE_KEYS[group]
    return [
        [str(entry[field]) for field in COLUMN_KEYS]
        for entry in payload[key]
    ]


def diff_tables(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    """比较两份表格产物（read_markdown / read_xlsx 的返回值）。"""
    problems: list[str] = []
    if left["headers"] != right["headers"]:
        problems.append(f"表头不一致：{left['headers']} != {right['headers']}")
    if left["meta"] != right["meta"]:
        problems.append("元数据不一致")
    if len(left["rows"]) != len(right["rows"]):
        problems.append(f"行数不一致：{len(left['rows'])} != {len(right['rows'])}")
    for index, (a, b) in enumerate(zip(left["rows"], right["rows"]), start=2):
        if a != b:
            problems.append(f"第 {index} 行不一致：{a} != {b}")
    return problems


# ---------------------------------------------------------------- 下拉框
def dropdown_options(src: dict[str, Any], group: str) -> list[dict[str, Any]]:
    """下拉框选项：按排序值升序，value=编码、label=展示文案。"""
    options = [
        {"value": item["code"], "label": item["display_text"], "sort": item["sort_order"]}
        for item in items(src, group)
    ]
    return sorted(options, key=lambda option: option["sort"])
