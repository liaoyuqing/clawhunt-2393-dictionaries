# 时间窗口字典

<!-- 由 scripts/build_dictionaries.py 从 data/dictionaries.yaml 生成，请勿手改 -->

- 字典：时间窗口字典（编码前缀 WIN_）
- 版本：1.0.0（初稿 · Stage i 蓝图与命名）
- 时间单位：天（1 天 = 24 小时，按绝对时长计算，不按日历日）
- 覆盖：5 个累进窗口同以 now 为起点，上界 7 < 30 < 90 < 180 < +∞ 天严格递增，并集 = [now, +∞)（含起点）
- 时区：Asia/Shanghai（UTC+8，无夏令时）
- 排序值：唯一且严格升序（10–50），可直接用于下拉框
- 数据源：data/dictionaries.yaml（唯一数据源，产物勿手改）
- 重新生成：python scripts/build_dictionaries.py

| 编码 | 名称 | 边界规则 | 展示文案 | 排序值 |
| --- | --- | --- | --- | --- |
| WIN_7D | 一周内 | [now, now+7d]：now ≤ t ≤ now+7×24h（含起点 now 与第 7 天边界，Asia/Shanghai） | 近 7 天 | 10 |
| WIN_30D | 一个月内 | [now, now+30d]：now ≤ t ≤ now+30×24h（含起点 now 与第 30 天边界，Asia/Shanghai） | 近 30 天 | 20 |
| WIN_90D | 三个月内 | [now, now+90d]：now ≤ t ≤ now+90×24h（含起点 now 与第 90 天边界，Asia/Shanghai） | 近 90 天 | 30 |
| WIN_180D | 半年内 | [now, now+180d]：now ≤ t ≤ now+180×24h（含起点 now 与第 180 天边界，Asia/Shanghai） | 近 180 天 | 40 |
| WIN_LONG_TERM | 长期 | [now, +∞)：t ≥ now（长期有效、无上限，Asia/Shanghai） | 不限时间（长期有效） | 50 |
