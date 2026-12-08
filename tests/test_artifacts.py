"""产物一致性：xlsx / md / json 同源，表头列齐，排序可直用。"""
from __future__ import annotations

import json

import dictlib as dl
from validate_dictionaries import run


def test_all_artifacts_exist(dist) -> None:
    for name in (
        "budget_tiers.xlsx",
        "budget_tiers.md",
        "time_windows.xlsx",
        "time_windows.md",
        "dictionaries.json",
    ):
        assert (dist / name).is_file(), name


def test_headers_are_the_five_columns(dist) -> None:
    for name in ("budget_tiers.md", "budget_tiers.xlsx", "time_windows.md", "time_windows.xlsx"):
        table = dl.read_markdown(dist / name) if name.endswith(".md") else dl.read_xlsx(dist / name)
        assert tuple(table["headers"]) == dl.COLUMNS, name


def test_row_counts_match_source(src: dict, dist) -> None:
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        assert len(dl.read_markdown(dist / f"{stem}.md")["rows"]) == len(dl.items(src, group))
        assert len(dl.read_xlsx(dist / f"{stem}.xlsx")["rows"]) == len(dl.items(src, group))


def test_md_and_xlsx_agree_cell_by_cell(dist) -> None:
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        assert dl.diff_tables(dl.read_markdown(dist / f"{stem}.md"), dl.read_xlsx(dist / f"{stem}.xlsx")) == []


def test_json_agrees_with_md(dist) -> None:
    payload = json.loads((dist / "dictionaries.json").read_text(encoding="utf-8"))
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        assert dl.json_rows(payload, group) == dl.read_markdown(dist / f"{stem}.md")["rows"]


def test_json_exposes_numeric_bounds_for_backend(dist) -> None:
    payload = json.loads((dist / "dictionaries.json").read_text(encoding="utf-8"))
    tiers = payload["budget_tiers"]
    assert tiers[0]["lower_cents"] == 0 and tiers[0]["upper_cents"] == 1_000_000
    top = next(t for t in tiers if t["code"] == "BUDGET_GE_500K")
    assert top["upper_cents"] is None and top["lower_cents"] == 50_000_000
    assert tiers[-1]["code"] == "BUDGET_NEGOTIABLE" and tiers[-1]["lower_cents"] is None
    windows = payload["time_windows"]
    assert [w["window_days"] for w in windows] == [7, 30, 90, 180, None]
    assert [w["lower_days"] for w in windows] == [0, 0, 0, 0, 0]


def test_metadata_is_identical_in_both_formats(src: dict, dist) -> None:
    for group in (dl.BUDGET, dl.TIME):
        stem = dl.GROUP_FILES[group]
        expected = [tuple(pair) for pair in dl.metadata(src, group)]
        assert [tuple(p) for p in dl.read_markdown(dist / f"{stem}.md")["meta"]] == expected
        assert [tuple(p) for p in dl.read_xlsx(dist / f"{stem}.xlsx")["meta"]] == expected


def test_sort_values_in_artifacts_are_strictly_increasing(dist) -> None:
    for name in ("budget_tiers.md", "budget_tiers.xlsx", "time_windows.md", "time_windows.xlsx"):
        table = dl.read_markdown(dist / name) if name.endswith(".md") else dl.read_xlsx(dist / name)
        orders = [int(row[4]) for row in table["rows"]]
        assert orders == sorted(set(orders)), name


def test_dropdown_options_are_sorted_and_unique(src: dict) -> None:
    """AC3：排序值可直接用于下拉框（value 唯一、按 sort 升序、label 非空）。"""
    for group in (dl.BUDGET, dl.TIME):
        options = dl.dropdown_options(src, group)
        assert [o["sort"] for o in options] == sorted(o["sort"] for o in options)
        assert len({o["value"] for o in options}) == len(options)
        assert len({o["label"] for o in options}) == len(options)
        assert all(o["label"].strip() for o in options)


def test_rebuild_reproduces_committed_artifacts(project_root, tmp_path) -> None:
    """可复现性：从数据源重新生成到临时目录，与仓库里的 artifacts/ 逐单元格一致。"""
    written = dl.build(project_root / "data" / "dictionaries.yaml", tmp_path)
    assert len(written) == 5
    fresh = dl.artifacts(tmp_path)
    committed = dl.artifacts(project_root / "artifacts")
    for name in ("budget_tiers.md", "budget_tiers.xlsx", "time_windows.md", "time_windows.xlsx"):
        assert dl.diff_tables(fresh[name], committed[name]) == [], name
    assert fresh["dictionaries.json"] == committed["dictionaries.json"]


def test_validator_reports_pass_on_shipped_tree(project_root) -> None:
    results = run(project_root / "data" / "dictionaries.yaml", project_root / "artifacts")
    failed = [item for item in results if not item["ok"]]
    assert failed == []
    assert len(results) == 20


ARTIFACT_NAMES = (
    "budget_tiers.md",
    "budget_tiers.xlsx",
    "time_windows.md",
    "time_windows.xlsx",
    "dictionaries.json",
)


def test_two_builds_are_byte_identical(tmp_path) -> None:
    """可复现性：同一数据源连续构建两次，五个产物逐字节相同（含 xlsx zip）。"""
    first, second = tmp_path / "first", tmp_path / "second"
    dl.build(dl.SOURCE_PATH, first)
    dl.build(dl.SOURCE_PATH, second)
    for name in ARTIFACT_NAMES:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


def test_xlsx_zip_timestamps_are_fixed(dist) -> None:
    """openpyxl 默认写当前时刻；构建时已重打包为固定 mtime，否则 sha256 每次都会变。"""
    import zipfile

    for name in ("budget_tiers.xlsx", "time_windows.xlsx"):
        with zipfile.ZipFile(dist / name) as zf:
            assert [info.date_time for info in zf.infolist()] == [dl.FIXED_ZIP_TIME] * len(zf.infolist())
            core = zf.read("docProps/core.xml").decode("utf-8")
            assert core.count("2026-01-01T00:00:00Z") == 2  # created 与 modified 都钉死
            assert "2026-12" not in core


def test_committed_artifacts_match_a_fresh_build_byte_for_byte(project_root, tmp_path) -> None:
    dl.build(dl.SOURCE_PATH, tmp_path)
    for name in ARTIFACT_NAMES:
        assert (tmp_path / name).read_bytes() == (project_root / "artifacts" / name).read_bytes(), name


def test_workbook_has_metadata_sheet(dist) -> None:
    from openpyxl import load_workbook

    for name in ("budget_tiers.xlsx", "time_windows.xlsx"):
        wb = load_workbook(dist / name, read_only=True)
        assert wb.sheetnames == [dl.GROUP_SHEET[dl.BUDGET if "budget" in name else dl.TIME], "元数据"]
        wb.close()