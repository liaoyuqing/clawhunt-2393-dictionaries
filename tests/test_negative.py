"""反向对照：把数据源故意改坏，校验必须变红（证明检查本身有效）。"""
from __future__ import annotations

import copy

import pytest

import dictlib as dl
import validate_dictionaries as v


@pytest.fixture()
def good() -> dict:
    return copy.deepcopy(dl.load_source())


def failing_ids(src: dict) -> set[str]:
    results: list[dict] = []
    v.check_source(src, results)
    return {item["id"] for item in results if not item["ok"]}


def test_baseline_is_green(good: dict) -> None:
    assert failing_ids(good) == set()


def test_overlap_is_detected(good: dict) -> None:
    good["budget_tiers"][1]["lower_cents"] = 999_999  # 与首档重叠 1 分
    assert "S06" in failing_ids(good)


def test_gap_is_detected(good: dict) -> None:
    good["budget_tiers"][1]["lower_cents"] = 1_000_001  # 1 分缝隙
    assert "S06" in failing_ids(good)


def test_double_inclusive_boundary_is_detected(good: dict) -> None:
    good["budget_tiers"][0]["upper_inclusive"] = True
    assert "S06" in failing_ids(good)


def test_open_boundary_pair_is_detected(good: dict) -> None:
    good["budget_tiers"][1]["lower_inclusive"] = False
    assert "S06" in failing_ids(good)


def test_closed_top_tier_is_detected(good: dict) -> None:
    good["budget_tiers"][-2]["upper_cents"] = 60_000_000
    assert "S06" in failing_ids(good)


def test_missing_negotiable_is_detected(good: dict) -> None:
    good["budget_tiers"].pop()
    assert "S04" in failing_ids(good) or "S05" in failing_ids(good)


def test_duplicate_sort_order_is_detected(good: dict) -> None:
    good["time_windows"][0]["sort_order"] = 20
    assert "S03" in failing_ids(good)


def test_unsorted_sort_order_is_detected(good: dict) -> None:
    good["time_windows"][0]["sort_order"], good["time_windows"][1]["sort_order"] = 20, 10
    assert "S03" in failing_ids(good)


def test_non_whole_yuan_boundary_is_detected(good: dict) -> None:
    good["budget_tiers"][1]["lower_cents"] = 1_000_050
    assert "S07" in failing_ids(good)
    assert "S06" in failing_ids(good)  # 同时与首档脱节


def test_missing_window_is_detected(good: dict) -> None:
    good["time_windows"].pop()
    assert "S08" in failing_ids(good)


def test_window_open_lower_bound_is_detected(good: dict) -> None:
    """左开区间会把「刚发布」的条目挡在「一周内」之外，必须被校验拦住。"""
    good["time_windows"][1]["lower_inclusive"] = False
    assert "S09" in failing_ids(good)


def test_window_upper_not_increasing_is_detected(good: dict) -> None:
    good["time_windows"][1]["upper_days"] = 5
    assert "S09" in failing_ids(good)


def test_window_upper_open_is_detected(good: dict) -> None:
    good["time_windows"][0]["upper_inclusive"] = False
    assert "S09" in failing_ids(good)


def test_window_start_not_now_is_detected(good: dict) -> None:
    good["time_windows"][2]["lower_days"] = 30
    assert "S09" in failing_ids(good)


def test_duplicate_display_text_is_detected(good: dict) -> None:
    good["budget_tiers"][1]["display_text"] = good["budget_tiers"][0]["display_text"]
    assert "S10" in failing_ids(good)


def test_pipe_in_name_is_detected(good: dict) -> None:
    good["budget_tiers"][0]["name"] = "1 万|以下"
    assert "S10" in failing_ids(good)


def test_cli_exit_code_is_one_on_bad_source(good: dict, tmp_path, capsys) -> None:
    import yaml

    good["budget_tiers"][1]["lower_cents"] = 999_999
    path = tmp_path / "broken.yaml"
    path.write_text(yaml.safe_dump(good, allow_unicode=True), encoding="utf-8")
    code = v.main(["--source", str(path), "--skip-artifacts"])
    out = capsys.readouterr().out
    assert code == 1
    assert "RESULT: FAIL" in out
    assert "[FAIL] S06" in out


def test_artifact_drift_is_detected(good: dict, project_root, tmp_path) -> None:
    import shutil

    shutil.copytree(project_root / "artifacts", tmp_path / "artifacts")
    md = tmp_path / "artifacts" / "budget_tiers.md"
    md.write_text(
        md.read_text(encoding="utf-8").replace("预算 1 万以下", "预算 1 万以内"),
        encoding="utf-8",
    )
    results: list[dict] = []
    v.check_artifacts(good, tmp_path / "artifacts", results)
    failed = {item["id"] for item in results if not item["ok"]}
    assert "A05" in failed or "A06" in failed


def test_missing_artifact_is_detected(good: dict, tmp_path) -> None:
    results: list[dict] = []
    v.check_artifacts(good, tmp_path, results)
    assert all(not item["ok"] for item in results)
    assert len(results) == 10