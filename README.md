# OMEGA-X Quantitative Research Archive

中国商品期货 37 活跃品种（2015–2026）系统迭代记录、数据与换月清洗逻辑、非 CTA 范式证伪账本及回测审计数据。

---

## 仓库内容

- [docs/DATA_ANOMALY_AND_ROLL_HYGIENE.md](docs/DATA_ANOMALY_AND_ROLL_HYGIENE.md) & [`framework/causal_roll_stitcher.py`](framework/causal_roll_stitcher.py)：期货连续合约构建中的 5 类数据异常（加法复权负价、换月往返跳变与跳空错算、日夜盘混批、外盘时区对齐、交易所字段变更）及因果换月与年化展期率实现。
- [docs/CARRY_FAILURE_ATTRIBUTION.md](docs/CARRY_FAILURE_ATTRIBUTION.md)：基于真实挂牌近远月展期率的国内商品 Carry 失效归因（现货基差因果倒挂、Basis Momentum 失效、硬止损剪尾、低波高滑点损耗、单边熊市 Beta）。
- [docs/FALSIFIED_PARADIGMS_ARCHIVE.md](docs/FALSIFIED_PARADIGMS_ARCHIVE.md)：国内商品日线上的 7 类非 CTA/Carry 范式实测证伪（PCA 残差回归、4F 统计套利、现货基差收敛、12 对产业链价差、同月季节性、郑商所 302 万行期权链 Barbell、外盘跨市场传导），统一按 `NextOpen` + 多档滑点 + SimNow 保证金约束测算。
- [docs/ITERATION_PLAYBOOK.md](docs/ITERATION_PLAYBOOK.md)：`Gen-1`（20–26 4t `+10.3%`）至 `OMEGA-X V5-G4`（20–26 4t `+39.1%`，MDD `-24.3%`，Sharpe `1.385`）的五代演进、消融与模块取舍记录。
- [`results/`](results/) & [`framework/risk_modules.py`](framework/risk_modules.py)：全量消融、0t/1t/2t/4t/联合压力、5 档杠杆扫描、三维参数高原、10 年滚动 Walk-Forward 审计 JSON，以及 `Hysteresis`、`CostVeto`、`SignedCorr`、`StopRiskCap`、`BlockBootstrap` 独立模块。

---

## OMEGA-X V5-G4 架构摘要

- 标的与撮合口径：中国商品期货 37 个活跃品种（贵金属、有色、黑色、能化、农产品、新能源），次日开盘（`NextOpen`）整手撮合，拆分计算隔夜与日内盈亏，计入换月双边冲击成本、一字涨跌停拦截、昨日成交量 2% 参与率上限及 SimNow 真实保证金 65% 占用上限。
- 信号与权重：多尺度 ATR 追踪止损趋势状态机（20%）、近远月期限结构 Carry（40%）、低换手波动率调整截面动量 XSMOM（30%）、16 对 1-to-1 外盘领先传导（10%，严格满足 `Global_date < China_date`）。
- 状态与风控层：全市场效率比（`MKT_ER`）状态倾斜、多腿共振/冲突调权、施密特迟滞滤波；风险预算层接入 OpenBB CBOE VIX 外生约束（次日生效），叠加 `CostVeto (0.30)`、`SignedCorr (0.70)` 与 `StopRiskCap (2.5%)`。
- 因果截断校验：在 `2023-06-30` 与 `2025-06-30` 两个截断点重跑全链路，截断前后逐日净值最大绝对偏差分别为 `3.73e-09` 与 `0.00e+00`。

---

## 回测与压测汇总

### V5-G4 全周期 × 多档滑点（初始资金 100 万，SimNow 65% 保证金上限，常态均杠杆 `3.3x`，均保证金 `53.8%`）

| 周期与滑点口径 | 净 CAGR | 最大回撤 MDD | Sharpe | 平均杠杆 | 平均/峰值保证金 |
|---|---:|---:|---:|---:|---:|
| 2020–2026 (`0t`) | `+52.63%` | `-24.64%` | `1.734` | `3.30x` | `53.8% / 68.4%` |
| 2020–2026 (`1t`) | `+50.16%` | `-24.10%` | `1.668` | `3.30x` | `53.8% / 68.1%` |
| 2020–2026 (`2t`) | `+48.47%` | `-23.88%` | `1.621` | `3.30x` | `53.8% / 66.5%` |
| 2020–2026 (`4t`) | `+39.13%` | `-24.31%` | `1.385` | `3.30x` | `53.8% / 67.0%` |
| 2020–2026 联合压力\* | `+26.22%` | `-24.81%` | `1.168` | `2.67x` | `56.5% / 67.0%` |
| 2015–2026 (`0t`) | `+33.31%` | `-29.76%` | `1.288` | `3.26x` | `52.2% / 68.1%` |
| 2015–2026 (`1t`) | `+30.10%` | `-31.86%` | `1.185` | `3.25x` | `51.9% / 68.8%` |
| 2015–2026 (`4t`) | `+18.95%` | `-41.60%` | `0.851` | `3.00x` | `48.0% / 66.6%` |

*\*联合压力口径：4 跳滑点 + 2 倍手续费 + 1.30 倍保证金 + 1% 昨日成交量参与率上限。*

### 参数平稳性与样本外 Walk-Forward（`results/g4_kama_plateau_walkforward_audit.json`）

- 参数高原（2020–2026，`2t`）：在 `Buffer ∈ [0.25, 0.45]`、`CostVeto ∈ [0.25, 0.35]`、`SignedCorr ∈ [0.50, 0.90]`、`TargetVol ∈ [36%, 45%]` 网格扰动下，2t CAGR 落于 `+41.3% ~ +48.5%`，Sharpe 落于 `1.505 ~ 1.621`，无孤立极值点。
- 滚动 Walk-Forward（2017–2026，`2t`，每年仅基于前 2 年数据定参，次年空仓起步盲跑）：
  - `2017–2026` 十年样本外拼接：CAGR `+23.17%`，MDD `-32.57%`，Sharpe `1.064`。
  - `2020–2026` 七年样本外拼接：CAGR `+37.19%`，MDD `-23.16%`，Sharpe `1.511`（7/7 年度正收益）。

---

## 目录结构

```text
omega-x-quant-research/
├── README.md                                        # 总览与汇总指标
├── LICENSE                                          # MIT
├── docs/
│   ├── DATA_ANOMALY_AND_ROLL_HYGIENE.md             # 期货数据异常诊断与因果换月清洗
│   ├── CARRY_FAILURE_ATTRIBUTION.md                 # 国内商品 Carry 失效归因
│   ├── ITERATION_PLAYBOOK.md                        # 五代迭代记录与杠杆拐点分析
│   └── FALSIFIED_PARADIGMS_ARCHIVE.md               # 7 类非 CTA/Carry 范式证伪账本
├── framework/
│   ├── causal_roll_stitcher.py                      # 因果主力换月与年化展期率模块
│   └── risk_modules.py                              # 风控过滤与区块重抽样组件
└── results/
    ├── v5_module_ablation_and_full_audit.json       # V5 模块消融与 12 年/7 年全档位审计
    ├── v5_leverage_kelly_sweep.json                 # 65% 保证金约束下 5 档杠杆扫描
    ├── g4_kama_plateau_walkforward_audit.json       # KAMA 消融、参数高原与 10 年 Walk-Forward
    └── non_cta_industrial_spreads_audit.json        # 12 对产业链价差套利证伪数据
```

---

## 说明

本仓库仅作量化研究记录与工程方法参考，不构成投资建议。历史回测不代表实盘表现。
