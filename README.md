# 会员空间平台 · 预算分档与时间窗口数据字典

供需条目用的两组数据字典：**预算分档**（6 档，只记档位、不记金额）与**时间窗口**（5 档）。
一份 YAML 数据源同时生成 **xlsx**、**Markdown**、**JSON** 三种同源产物，附生成器、独立校验脚本与 pytest 测试。

- 预算分档：5 个数值区间互斥覆盖 `[0, +∞)` 分，另有「面议」一类不参与数值分档。
- 时间窗口：5 个累进窗口同以检索时刻 `now` 为起点，规则为 `[now, now+Nd]`（两端闭：含起点与第 N 天边界）。
- 两组都有唯一且严格升序的排序值，可直接做下拉框（`sort_order` 10 起、步长 10）。
- 全本地依赖（PyYAML / openpyxl / pytest），不联网、不引第三方 SDK、不含任何客户名与个人信息。

## 1. 目录结构

```text
data/dictionaries.yaml            唯一数据源（改字典只改这里）
scripts/dictlib.py                渲染、读回、跨格式比对的公共库
scripts/build_dictionaries.py     生成 artifacts/ 三份产物；--check 校验可复现性
scripts/validate_dictionaries.py  独立校验脚本（20 项，退出码 0/1）
scripts/inspect_artifacts.py      打印产物统计（docs/evidence 的来源）
tests/                            pytest 测试（76 项：结构 / 区间 / 文案 / 产物 / 可复现 / 反向对照）
artifacts/budget_tiers.xlsx            预算分档 xlsx（主表 + 元数据表）
artifacts/budget_tiers.md              预算分档 Markdown
artifacts/time_windows.xlsx            时间窗口 xlsx
artifacts/time_windows.md              时间窗口 Markdown
artifacts/dictionaries.json            机器可读产物（后端/前端可直接消费）
docs/evidence/                    真实命令输出（pytest / 校验 / 产物统计 / 复现比对）
```

`artifacts/` 下的文件是**产物**，不要手改：任何修改都会被 `build_dictionaries.py --check` 与测试判红。

## 2. 字段说明

| 字段（中文列名） | 数据源键 | 含义 | 示例 |
| --- | --- | --- | --- |
| 编码 | `code` | 稳定英文编码，落库与外键用它；大写蛇形，前缀区分组 | `BUDGET_10K_50K`、`WIN_90D` |
| 名称 | `name` | 业务名称，与工单原文一致 | `1–5 万元`、`三个月内` |
| 边界规则 | `boundary_rule` | 由数值字段渲染，写明区间与开闭 | `[1000000, 5000000) 分（1 万元 ≤ 金额 < 5 万元）` |
| 展示文案 | `display_text` | 下拉框里给人看的文案 | `预算 1–5 万`、`近 90 天` |
| 排序值 | `sort_order` | 整数，唯一严格升序，下拉框直接按它排 | `10`…`60` |

数据源里还有渲染边界规则用的数值字段，**它们才是唯一事实**：

- 预算：`lower_cents` / `upper_cents`（单位「分」，`null` 表示无界）、`lower_inclusive` / `upper_inclusive`；
- 时间：`lower_days` / `upper_days`（单位「天」）、`lower_inclusive` / `upper_inclusive`。

边界规则文案不是手写的，而是由这些字段渲染（`scripts/dictlib.py` 的 `budget_rule_text` / `window_rule_text`）。
校验脚本会把文案**解析回数值**与字段比对（`scripts/validate_dictionaries.py` 的 `parse_budget_rule`），文案与数据不一致会直接失败。

## 3. 预算分档字典（6 档）

| 编码 | 名称 | 边界规则（分） | 展示文案 | 排序值 |
| --- | --- | --- | --- | --- |
| `BUDGET_LT_10K` | 1 万元以下 | `[0, 1000000)` | 预算 1 万以下 | 10 |
| `BUDGET_10K_50K` | 1–5 万元 | `[1000000, 5000000)` | 预算 1–5 万 | 20 |
| `BUDGET_50K_200K` | 5–20 万元 | `[5000000, 20000000)` | 预算 5–20 万 | 30 |
| `BUDGET_200K_500K` | 20–50 万元 | `[20000000, 50000000)` | 预算 20–50 万 | 40 |
| `BUDGET_GE_500K` | 50 万元以上 | `[50000000, +∞)` | 预算 50 万以上 | 50 |
| `BUDGET_NEGOTIABLE` | 面议 | 无数值区间（金额字段为空） | 预算面议 | 60 |

### 3.1 开闭规则与覆盖证明

- 五个数值档统一 **左闭右开** `[a, b)`：下界属于本档，上界不属于本档。
- 两档共享同一个边界值，且**边界只归右档**：`1000000` 分属于 `BUDGET_10K_50K`，不属于 `BUDGET_LT_10K`。
  因此两两交集为空（不重叠），相邻档该值衔接（无缝隙）。
- 起点 `0` 落在首档（含下界），末档上界开放，覆盖 `[0, +∞)`。
- 覆盖证明（校验脚本原样输出）：

```text
覆盖证明（预算分档字典）：BUDGET_LT_10K [0, 1000000) ∪ BUDGET_10K_50K [1000000, 5000000)
  ∪ BUDGET_50K_200K [5000000, 20000000) ∪ BUDGET_200K_500K [20000000, 50000000)
  ∪ BUDGET_GE_500K [50000000, +∞) = [0, +∞) 分（互斥分段）
  └ 无数值区间档：['BUDGET_NEGOTIABLE']（面议独立一类，不参与数值分档）
```

「面议」是独立一类：条目的 `amount_cents` 为空、`budget_tier_code = BUDGET_NEGOTIABLE`，不参与数值区间，也不破坏上面的覆盖证明。

### 3.2 单位：为什么「1 万以下」是 `[0, 1000000)` 分

平台约定金额一律以「分」存整数（1 元 = 100 分），而分档名称用的是「万元」：

```text
1 万元 = 10000 元 = 10000 × 100 = 1000000 分
```

所以「1 万以下」在存储层是 `[0, 1000000)` 分，**不是** `[0, 10000)`。字典同时给出两种口径：区间用「分」（可与数据库字段直接比较），括号内用「万元」（人读）。
这是同类字典最常见的错位，测试 `tests/test_intervals.py::test_budget_boundaries_match_yuan_names` 专门锁死这张换算表。

## 4. 时间窗口字典（5 档）

| 编码 | 名称 | 边界规则 | 展示文案 | 排序值 |
| --- | --- | --- | --- | --- |
| `WIN_7D` | 一周内 | `[now, now+7d]` | 近 7 天 | 10 |
| `WIN_30D` | 一个月内 | `[now, now+30d]` | 近 30 天 | 20 |
| `WIN_90D` | 三个月内 | `[now, now+90d]` | 近 90 天 | 30 |
| `WIN_180D` | 半年内 | `[now, now+180d]` | 近 180 天 | 40 |
| `WIN_LONG_TERM` | 长期 | `[now, +∞)` | 不限时间（长期有效） | 50 |

### 4.1 开闭规则与边界日

- `now` 是**检索时刻**（服务端时间，UTC 存储、按 `Asia/Shanghai` 展示）。
- 区间 `[now, now+Nd]`：**左闭**（恰好等于 `now`，即刚发布/刚发生、已过 0 秒的条目，算本档）、**右闭**（`now + N×24h` 那一刻仍算本档）。
- 边界日说明：第 7 天 24:00（即 `now+168h`）属于「一周内」，超过 1 秒就只剩更宽的档命中；
  测试 `test_just_past_the_boundary_drops_to_next_window` 用 `7.0001` 天固定这个行为。
- 起点用闭区间是因为列表默认按发布时间倒序：若写成 `(now, …]`，页面刷新瞬间刚发布的条目会五档全不命中，直接从列表里消失。
- 按**绝对时长** `24h×N` 计算，不按日历日，所以跨月、跨年、闰日都不影响边界；
- `Asia/Shanghai` 固定 UTC+8 且无夏令时，不存在「某天某小时不存在」的坑；跨时区比较一律先转 UTC 时间戳。
- 「一个月内」= 30 天、「三个月内」= 90 天、「半年内」= 180 天，是本单明确的口径；若要自然月请另立日历档。

### 4.2 为什么是累进而非互斥分段

档位名称是「一个月内」而不是「7–30 天」，所以五档定义为**该时长以内**的累进集合：
`[now,7] ⊂ [now,30] ⊂ [now,90] ⊂ [now,180] ⊂ [now,+∞)`。
若按互斥分段（7–30 天叫「一个月内」），选「一个月内」会漏掉最近 7 天发布的条目，与档位名直接冲突。
因此本组校验的是「同一 `now` 起点 + 含起点 + 上界严格递增 + 两端闭」，而不是互斥；`sort_order` 升序即由窄到宽，单选天然可用。

### 4.3 用于「发布时间倒查」的等价式

字典的边界是「距 now 的时长」。若要筛「最近 N 天发布」，等价谓词只需把参照点换成 `now`：

```sql
published_at >= now() - make_interval(days => :n)
  AND published_at <= now()
```

同样是两端闭：`now` 那一刻算在内，`now - N 天` 那一刻也算在内（与字典 `[now-Nd, now]` 完全对齐）。

## 5. 生成与校验（可复现）

环境：Python 3.11.9（3.11+ 均可），依赖见 `requirements.txt`。

```bash
pip install -r requirements.txt

python scripts/build_dictionaries.py            # 生成 artifacts/ 五个产物
python scripts/build_dictionaries.py --check    # 重新生成到临时目录，逐单元格 + 逐 sha256 比对（不改产物）
python scripts/validate_dictionaries.py         # 20 项校验，退出码 0/1
python -m pytest -q                             # 76 项测试
python scripts/inspect_artifacts.py             # 产物行数/字节数/sha256 摘要
python scripts/evidence.py                      # 重生成 docs/evidence/ 四份证据（输出已脱敏）
```

### 5.0 字节级可复现（xlsx 也能按 sha256 比对）

openpyxl 保存时会把 zip 条目 mtime 与 `docProps/core.xml` 的 `dcterms:modified` 写成当前时刻，
同一份数据两次生成会得到不同字节，`--check` 与 sha256 对比都会假红。构建因此额外做了两件事（`scripts/dictlib.py`）：

1. 工作簿属性 `created` / `modified` 固定为 `2026-01-01T00:00:00Z`；
2. `normalize_zip()` 按原顺序重打包全部 zip 条目，`date_time=(2026,1,1,0,0,0)`，并把 `core.xml` 里被 openpyxl 覆盖的 `modified` 钉回同一定值。

因此相同数据源 + 相同依赖版本下，`budget_tiers.xlsx` 等五个产物**逐字节可复现**；
`--check` 对每个文件同时输出 `[SHA256]` 行，仓库产物与重生成产物必须完全一致才算 PASS。
测试 `test_two_builds_are_byte_identical`、`test_xlsx_zip_timestamps_are_fixed`、`test_committed_artifacts_match_a_fresh_build_byte_for_byte` 锁死这一点。

### 5.1 证据如何生成（可复现同样的脱敏结果）

`docs/evidence/*.txt` 不是手抄的：`python scripts/evidence.py` 会依次执行上面的 pytest / validate / `--check` / inspect 四条命令，
把 stdout+stderr 经正则脱敏后写入 `docs/evidence/`，并在文件末尾追加 `# command:` 与 `# exit_code:`。

脱敏规则（`scripts/evidence.py` 的 `sanitize()`，复核者可逐条对照）：

| 原始内容 | 脱敏后 |
| --- | --- |
| 任意 Windows 绝对路径（`C:\\Users\\...\\python.exe`、`E:\\...\\run-clean`） | `<repo>` |
| `platform win32 -- Python 3.11.9, pytest-8.4.2, pluggy-1.7.0 -- <python.exe>` | `platform sanitized -- Python 3.11.9 / pytest 8.4.2` |
| `metadata: {'Platform': ..., 'JAVA_HOME': ...}` 整行 | `metadata: sanitized` |
| `plugins: hypothesis-..., ...` 长清单 | `plugins: sanitized` |
| `rootdir: <绝对路径>` | `rootdir: <repo>` |

保留 `76 passed` 与耗时、每条用例的 PASSED 行、以及末尾的命令行与退出码——脱敏只去掉主机环境信息，不改测试结论。

预期输出（本机实测，节选；完整输出见 `docs/evidence/`）：

```text
$ python scripts/validate_dictionaries.py
[PASS] S01 … [PASS] A10
合计 20 项：通过 20，失败 0
RESULT: PASS

$ python -m pytest -q
76 passed

$ python scripts/build_dictionaries.py --check
[IDENTICAL] budget_tiers.md  [IDENTICAL] budget_tiers.xlsx
[IDENTICAL] time_windows.md  [IDENTICAL] time_windows.xlsx
RESULT: PASS（artifacts/ 与数据源一致，可复现）
```

## 6. 校验覆盖的 20 项

| 编号 | 检查 | 说明 |
| --- | --- | --- |
| S01–S03 | 数据源元信息 / 编码唯一与命名 / 排序值唯一升序 | 编码大写蛇形、分组前缀正确 |
| S04–S05 | 预算 ≥ 6 档 / 面议唯一 | AC1 的档数下限 |
| S06 | 预算区间不重叠、无缝隙、覆盖 `[0, +∞)` | 首尾相接 + 边界只归一侧 |
| S07 | 边界为整数分且为整元 | 不允许出现小数元 |
| S08–S09 | 时间窗口 5 档齐全 / 累进、含起点 now、两端闭 | AC2 |
| S10 | 名称与展示文案非空、唯一、不含竖线字符 | 防止把 Markdown 表撑坏 |
| A01–A03 | 产物齐全 / xlsx 表头 / md 表头 | 五列且顺序一致 |
| A04 | 行数一致（md = xlsx = json = 源） | 三种格式同源 |
| A05–A06 | md 与 xlsx 逐单元格一致 / json 与 md 一致 | 逐格比对，不是抽查 |
| A07 | 元数据在两种格式里一致且与数据源相符 | 版本、单位、时区、覆盖说明 |
| A08 | 边界规则文案解析回数值与开闭标记 | 文案与数据不允许不一致 |
| A09 | 产物中的排序值唯一升序 | AC3：下拉框直接可用 |
| A10 | md 每行列数与表头一致 | 表格结构完整 |

`tests/test_negative.py` 是**反向对照**：故意把数据源改坏（重叠 1 分、留 1 分缝隙、双闭边界、重复排序值、窗口上界倒退、缺档、改坏产物单元格），断言校验与 CLI 退出码必须变红——证明这些检查真的会报警，而不是恒绿。

## 7. 证据

| 文件 | 内容 |
| --- | --- |
| `docs/evidence/pytest-run.txt` | `python -m pytest -v` 全量输出（76 passed） |
| `docs/evidence/validate-run.txt` | 20 项校验逐条 PASS 与覆盖证明、退出码 |
| `docs/evidence/build-check.txt` | `--check` 复现比对：五份产物 IDENTICAL |
| `docs/evidence/artifacts.txt` | 行数、表头、字节数、sha256 前 12 位 |

## 8. 对接点（后端 / 前端）

- **后端**：直接读 `artifacts/dictionaries.json`（或 `data/dictionaries.yaml`）落库到字典表。
- **预算过滤**用闭开区间，`upper_cents` 为 `null` 时省略上界：

```sql
-- :lo / :hi 来自字典（分），:hi 为空时不加 AND 上界
amount_cents >= :lo
  AND amount_cents < :hi
```

- **面议**：`amount_cents IS NULL`，档位恒为 `BUDGET_NEGOTIABLE`，不要参与数值排序比较。
- **前端下拉**：取 `{ value: code, label: display_text }`，按 `sort_order` 升序；金额不展示，避免把档位误读成报价。
- **时间下拉**：同样按 `sort_order` 升序，选项顺序即由窄到宽。
- **落库约束**：条目表存 `budget_tier_code` / `time_window_code` 两个编码列，加 CHECK 约束限定在字典集合内；不存展示文案，文案随字典版本升级。

## 9. 已知边界与设计取舍

- 字典不含币种：按平台约定默认人民币；多币种需要另加 `currency` 维度，不能直接复用这套边界。
- 不含税费口径与分期：预算档只表达量级，不代表合同金额。
- 「长期」无上界：作为筛选条件时建议按「无截止时间」处理，不要生成一个无限大的数值比较。
- 时间窗口按 `24h×N`（30/90/180 天），不是自然月；需要自然月时另立日历口径。
- `0` 元条目落 `BUDGET_LT_10K`；负数金额视为脏数据，字典不为其设档。
- 档位边界目前都是整万元；要新增「3 万以下」只需改 YAML 后重跑生成与校验，排序值可插空（步长 10 已留余量）。
- 版本 `1.0.0` 为初稿：档位切分（尤其 1–5 万 / 5–20 万）仍待业务确认，定稿后升 `schema_version` 并重生成。
- 交付物只含虚构数据，不含客户名称、个人信息或任何密钥。

## 10. 技术约定遵循情况

- 金额以「分」存整数：字典边界全部是分（S07 校验整数与整元）。
- 不引入向境外发送数据的第三方 SDK：仅 PyYAML、openpyxl、pytest，全部本地运行。
- 配置与密钥走环境变量：本单无需任何密钥。
- 依赖其他工单的接口：无。字典是纯数据产物，后端可直接落库。
