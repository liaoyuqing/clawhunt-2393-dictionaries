"""边界规则文案：数值/开闭标记必须与字段一致，且用万元展示。"""
from __future__ import annotations

import pytest

import dictlib as dl
from validate_dictionaries import parse_budget_rule, parse_window_rule


def test_budget_rule_text_golden(src: dict) -> None:
    """锁定文案格式：区间用「分」，括号里用万元展示。"""
    got = [row["boundary_rule"] for row in dl.rows(src, dl.BUDGET)]
    assert got == [
        "[0, 1000000) 分（0 元 ≤ 金额 < 1 万元）",
        "[1000000, 5000000) 分（1 万元 ≤ 金额 < 5 万元）",
        "[5000000, 20000000) 分（5 万元 ≤ 金额 < 20 万元）",
        "[20000000, 50000000) 分（20 万元 ≤ 金额 < 50 万元）",
        "[50000000, +∞) 分（金额 ≥ 50 万元）",
        "无数值区间（面议，金额字段为空，不参与数值分档）",
    ]


def test_window_rule_text_golden(src: dict) -> None:
    got = [row["boundary_rule"] for row in dl.rows(src, dl.TIME)]
    assert got == [
        "[now, now+7d]：now ≤ t ≤ now+7×24h（含起点 now 与第 7 天边界，Asia/Shanghai）",
        "[now, now+30d]：now ≤ t ≤ now+30×24h（含起点 now 与第 30 天边界，Asia/Shanghai）",
        "[now, now+90d]：now ≤ t ≤ now+90×24h（含起点 now 与第 90 天边界，Asia/Shanghai）",
        "[now, now+180d]：now ≤ t ≤ now+180×24h（含起点 now 与第 180 天边界，Asia/Shanghai）",
        "[now, +∞)：t ≥ now（长期有效、无上限，Asia/Shanghai）",
    ]


def test_budget_rule_text_parses_back_to_fields(src: dict) -> None:
    for tier in dl.numeric_items(src, dl.BUDGET):
        parsed = parse_budget_rule(dl.budget_rule_text(tier))
        assert parsed is not None, tier["code"]
        assert parsed["lower"] == tier["lower_cents"]
        assert parsed["upper"] == tier["upper_cents"]
        assert parsed["lower_inclusive"] is tier["lower_inclusive"]
        assert parsed["upper_inclusive"] is tier["upper_inclusive"]


def test_window_rule_text_parses_back_to_fields(src: dict) -> None:
    for window in dl.numeric_items(src, dl.TIME):
        if window["upper_days"] is None:  # 长期档无上界，由 golden 用例单独锁定
            assert "t ≥ now" in dl.window_rule_text(window)
            continue
        parsed = parse_window_rule(dl.window_rule_text(window))
        assert parsed is not None, window["code"]
        assert parsed["upper_days"] == window["upper_days"]
        assert parsed["lower_inclusive"] is window["lower_inclusive"]
        assert parsed["upper_inclusive"] is window["upper_inclusive"]
        assert (parsed["op_low"], parsed["op_high"]) == ("≤", "≤")


def test_rule_texts_are_unique(src: dict) -> None:
    for group in (dl.BUDGET, dl.TIME):
        rules = [row["boundary_rule"] for row in dl.rows(src, group)]
        assert len(rules) == len(set(rules))


def test_amount_display_uses_wan_not_raw_cents(src: dict) -> None:
    for tier in dl.numeric_items(src, dl.BUDGET):
        text = dl.budget_rule_text(tier)
        assert "万元" in text or "0 元" in text
        assert " 分（" in text


@pytest.mark.parametrize("cents,expected", [(0, "0 元"), (1_000_000, "1 万元"), (5_000_000, "5 万元"), (50_000_000, "50 万元")])
def test_yuan_text(cents: int, expected: str) -> None:
    assert dl.yuan_text(cents) == expected
