"""区间数学：预算互斥覆盖、时间窗口累进嵌套、开闭标记、边界点归属。"""
from __future__ import annotations

import pytest

import dictlib as dl

BUDGET_SAMPLES = [
    0,
    1,
    999_999,
    1_000_000,
    4_999_999,
    5_000_000,
    19_999_999,
    20_000_000,
    49_999_999,
    50_000_000,
    123_456_789,
    10 ** 12,
]

WINDOW_SAMPLES = [0.5, 1, 7, 7.5, 30, 30.5, 90, 90.5, 180, 181, 10_000]


def owns(value: float, item: dict, group: str) -> bool:
    low, high = dl.interval(item, group)
    if low is not None:
        if value < low or (value == low and not item["lower_inclusive"]):
            return False
    if high is not None:
        if value > high or (value == high and not item["upper_inclusive"]):
            return False
    return True


# ------------------------------------------------------------------ 预算分档
def test_budget_intervals_are_left_closed_right_open(src: dict) -> None:
    for tier in dl.numeric_items(src, dl.BUDGET):
        assert tier["lower_inclusive"] is True, tier["code"]
        assert tier["upper_inclusive"] is False, tier["code"]


def test_budget_chain_has_no_gap_and_no_overlap(src: dict) -> None:
    numeric = dl.numeric_items(src, dl.BUDGET)
    for prev, cur in zip(numeric, numeric[1:]):
        _, prev_high = dl.interval(prev, dl.BUDGET)
        cur_low, _ = dl.interval(cur, dl.BUDGET)
        assert prev_high == cur_low, f"{prev['code']} 上界 != {cur['code']} 下界"
        # 边界只归属右侧：prev 不含、cur 含
        assert prev["upper_inclusive"] is False
        assert cur["lower_inclusive"] is True


def test_budget_starts_at_zero_and_ends_open(src: dict) -> None:
    first = dl.numeric_items(src, dl.BUDGET)[0]
    last = dl.numeric_items(src, dl.BUDGET)[-1]
    assert dl.interval(first, dl.BUDGET)[0] == 0
    assert dl.interval(last, dl.BUDGET)[1] is None


def test_every_sample_amount_falls_into_exactly_one_budget_tier(src: dict) -> None:
    for value in BUDGET_SAMPLES:
        hits = [it["code"] for it in dl.numeric_items(src, dl.BUDGET) if owns(value, it, dl.BUDGET)]
        assert len(hits) == 1, f"{value} 分命中 {hits}"


def test_boundary_amounts_belong_to_exactly_one_tier(src: dict) -> None:
    boundaries = sorted({dl.interval(it, dl.BUDGET)[0] for it in dl.numeric_items(src, dl.BUDGET)})
    assert boundaries == [0, 1_000_000, 5_000_000, 20_000_000, 50_000_000]
    for value in boundaries:
        hits = [it["code"] for it in dl.numeric_items(src, dl.BUDGET) if owns(value, it, dl.BUDGET)]
        assert len(hits) == 1, f"边界 {value} 分命中 {hits}"


def test_negative_amount_is_out_of_scope(src: dict) -> None:
    assert not [it for it in dl.numeric_items(src, dl.BUDGET) if owns(-1, it, dl.BUDGET)]


def test_negotiable_tier_has_no_numeric_bounds(src: dict) -> None:
    negotiable = [it for it in dl.items(src, dl.BUDGET) if it["code"] == "BUDGET_NEGOTIABLE"]
    assert len(negotiable) == 1
    tier = negotiable[0]
    assert tier["lower_cents"] is None and tier["upper_cents"] is None
    assert tier["lower_inclusive"] is None and tier["upper_inclusive"] is None
    # 面议类不参与数值覆盖：其余 5 档已覆盖 [0, +∞)
    assert len(dl.numeric_items(src, dl.BUDGET)) == len(dl.items(src, dl.BUDGET)) - 1


def test_budget_boundaries_are_integer_cents_and_whole_yuan(src: dict) -> None:
    for tier in dl.numeric_items(src, dl.BUDGET):
        for value in dl.interval(tier, dl.BUDGET):
            if value is None:
                continue
            assert isinstance(value, int) and not isinstance(value, bool)
            assert value % 100 == 0, f"{tier['code']} 边界 {value} 分不是整元"
            assert value % dl.WAN_CENTS == 0, "本单所有档位边界都是整万元"


def test_budget_boundaries_match_yuan_names(src: dict) -> None:
    expected = {
        "BUDGET_LT_10K": (0, 1_000_000),
        "BUDGET_10K_50K": (1_000_000, 5_000_000),
        "BUDGET_50K_200K": (5_000_000, 20_000_000),
        "BUDGET_200K_500K": (20_000_000, 50_000_000),
        "BUDGET_GE_500K": (50_000_000, None),
    }
    for tier in dl.numeric_items(src, dl.BUDGET):
        assert dl.interval(tier, dl.BUDGET) == expected[tier["code"]], tier["code"]


# ------------------------------------------------------------------ 时间窗口
def test_window_intervals_are_closed_on_both_ends(src: dict) -> None:
    """「N 天内」= [now, now+N 天]：起点 now 与第 N 天边界都算在窗口内。"""
    for window in dl.numeric_items(src, dl.TIME):
        assert window["lower_inclusive"] is True, window["code"]
        assert window["upper_inclusive"] is True, window["code"]


def test_windows_share_the_same_start(src: dict) -> None:
    for window in dl.numeric_items(src, dl.TIME):
        assert dl.interval(window, dl.TIME)[0] == 0, window["code"]


def test_window_uppers_strictly_increase_and_end_open(src: dict) -> None:
    uppers = [dl.interval(it, dl.TIME)[1] for it in dl.numeric_items(src, dl.TIME)]
    assert uppers == [7, 30, 90, 180, None]


def test_windows_are_nested(src: dict) -> None:
    """累进窗口：窄档的任意时刻必然落在所有更宽档内。"""
    numeric = dl.numeric_items(src, dl.TIME)
    for value in WINDOW_SAMPLES:
        hits = [it["code"] for it in numeric if owns(value, it, dl.TIME)]
        expected = [
            it["code"] for it in numeric
            if it["upper_days"] is None or value <= it["upper_days"]
        ]
        assert hits == expected, f"{value} 天命中 {hits}，期望 {expected}"


def test_each_age_has_one_narrowest_window(src: dict) -> None:
    numeric = dl.numeric_items(src, dl.TIME)
    for value in WINDOW_SAMPLES:
        hits = [(it["code"], it["upper_days"]) for it in numeric if owns(value, it, dl.TIME)]
        assert hits, f"{value} 天没有任何窗口命中"
        finite = [upper for _, upper in hits if upper is not None]
        if not finite:
            assert hits == [("WIN_LONG_TERM", None)]
            continue
        assert hits[0][1] == min(finite), f"{value} 天最窄窗口不是 {hits[0]}"


def test_window_days_match_the_five_names(src: dict) -> None:
    got = [(it["code"], dl.interval(it, dl.TIME)) for it in dl.items(src, dl.TIME)]
    assert got == [
        ("WIN_7D", (0, 7)),
        ("WIN_30D", (0, 30)),
        ("WIN_90D", (0, 90)),
        ("WIN_180D", (0, 180)),
        ("WIN_LONG_TERM", (0, None)),
    ]


def test_now_itself_is_in_every_window(src: dict) -> None:
    """刚发布/刚发生的条目（t = now，已过 0 秒）必须被「一周内」等窗口收录。"""
    hits = [it["code"] for it in dl.numeric_items(src, dl.TIME) if owns(0, it, dl.TIME)]
    assert hits == ["WIN_7D", "WIN_30D", "WIN_90D", "WIN_180D", "WIN_LONG_TERM"]


def test_one_second_old_item_is_still_in_every_window(src: dict) -> None:
    second = 1 / 86_400  # 1 秒，单位为天
    hits = [it["code"] for it in dl.numeric_items(src, dl.TIME) if owns(second, it, dl.TIME)]
    assert len(hits) == 5


@pytest.mark.parametrize(
    "days,expected",
    [
        (7, ["WIN_7D", "WIN_30D", "WIN_90D", "WIN_180D", "WIN_LONG_TERM"]),
        (30, ["WIN_30D", "WIN_90D", "WIN_180D", "WIN_LONG_TERM"]),
        (90, ["WIN_90D", "WIN_180D", "WIN_LONG_TERM"]),
        (180, ["WIN_180D", "WIN_LONG_TERM"]),
    ],
)
def test_window_upper_boundary_is_inclusive(src: dict, days: int, expected: list[str]) -> None:
    hits = [it["code"] for it in dl.numeric_items(src, dl.TIME) if owns(days, it, dl.TIME)]
    assert hits == expected


def test_just_past_the_boundary_drops_to_next_window(src: dict) -> None:
    hits = [it["code"] for it in dl.numeric_items(src, dl.TIME) if owns(7.0001, it, dl.TIME)]
    assert hits[0] == "WIN_30D"
