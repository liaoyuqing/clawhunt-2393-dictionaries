"""数据源结构与命名约定。"""
from __future__ import annotations

import re

import dictlib as dl

CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def test_metadata_is_complete(src: dict) -> None:
    for key in ("schema_version", "status", "currency_unit", "display_unit", "timezone"):
        assert src.get(key), f"缺少元信息 {key}"
    assert src["currency_unit"] == "cent"
    assert "1 元 = 100 分" in src["currency_note"]
    assert src["display_unit"] == "wan"
    assert src["timezone"] == "Asia/Shanghai"


def test_budget_has_at_least_six_tiers(src: dict) -> None:
    assert len(dl.items(src, dl.BUDGET)) >= 6


def test_budget_codes_follow_the_agreed_list(src: dict) -> None:
    assert [it["code"] for it in dl.items(src, dl.BUDGET)] == [
        "BUDGET_LT_10K",
        "BUDGET_10K_50K",
        "BUDGET_50K_200K",
        "BUDGET_200K_500K",
        "BUDGET_GE_500K",
        "BUDGET_NEGOTIABLE",
    ]


def test_window_codes_follow_the_agreed_list(src: dict) -> None:
    assert [it["code"] for it in dl.items(src, dl.TIME)] == [
        "WIN_7D",
        "WIN_30D",
        "WIN_90D",
        "WIN_180D",
        "WIN_LONG_TERM",
    ]


def test_codes_are_unique_upper_snake_case(src: dict) -> None:
    codes = [it["code"] for group in (dl.BUDGET, dl.TIME) for it in dl.items(src, group)]
    assert len(codes) == len(set(codes))
    for code in codes:
        assert CODE_RE.match(code), code


def test_codes_carry_group_prefix(src: dict) -> None:
    assert all(it["code"].startswith("BUDGET_") for it in dl.items(src, dl.BUDGET))
    assert all(it["code"].startswith("WIN_") for it in dl.items(src, dl.TIME))


def test_sort_orders_are_strictly_increasing(src: dict) -> None:
    for group, low, high in ((dl.BUDGET, 10, 60), (dl.TIME, 10, 50)):
        orders = [it["sort_order"] for it in dl.items(src, group)]
        assert all(isinstance(o, int) and not isinstance(o, bool) for o in orders)
        assert orders == sorted(set(orders)), f"{group} 排序值重复或未升序：{orders}"
        assert [o for o in orders if o % 10] == [], f"{group} 排序值应留出 10 的步长：{orders}"
        assert orders[0] == low and orders[-1] == high


def test_names_and_display_text_are_unique(src: dict) -> None:
    for group in (dl.BUDGET, dl.TIME):
        items = dl.items(src, group)
        names = [it["name"] for it in items]
        displays = [it["display_text"] for it in items]
        assert len(names) == len(set(names))
        assert len(displays) == len(set(displays))
        for text in names + displays:
            assert text.strip() and "|" not in text


def test_budget_tiers_store_no_amounts(src: dict) -> None:
    """只记分档不记金额：数据源不得出现具体报价字段。"""
    for tier in dl.items(src, dl.BUDGET):
        assert not any("price" in key or "amount" in key or "quote" in key for key in tier)
