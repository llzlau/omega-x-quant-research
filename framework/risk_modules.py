"""
Module: framework.risk_modules
Business Role: 通用机构级多品种期货风控与防过拟合开源组件（零私有路径、零外部专有数据依赖）
Core Outputs:
  - apply_hysteresis_filter: 信号迟滞滤波器（Schmitt Trigger，抑制零轴微调滑点税）
  - compute_cost_veto_mask: 先验微结构滑点/ATR 开仓门禁（绝不拦截平仓/减仓）
  - compute_signed_corr_penalties: 板块内带符号同向相关性去拥挤（只罚同向共振，不罚板块内对冲）
  - compute_stop_risk_cap: 单笔 ATR 硬止损权益预算封顶
  - block_bootstrap_ci: 60日区块重抽样置信区间检验（检验年化与夏普是否显著不跨零）
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np
import pandas as pd


def apply_hysteresis_filter(
    sig_df: pd.DataFrame,
    entry_th: float = 0.14,
    exit_th: float = 0.05,
) -> pd.DataFrame:
    """
    严格因果的信号迟滞滤波器（Schmitt Trigger）：
    - 空仓(0)时，仅当 |sig| >= entry_th 才建仓；
    - 持仓中，仅当 |sig| < exit_th 或反向突破 entry_th 才平仓/反手。
    """
    arr = sig_df.values.astype(float)
    n_days, n_syms = arr.shape
    out = np.zeros_like(arr)

    for j in range(n_syms):
        active_dir = 0
        for t in range(n_days):
            s = arr[t, j]
            if np.isnan(s):
                active_dir = 0
                out[t, j] = 0.0
                continue
            if active_dir == 0:
                if s >= entry_th:
                    active_dir = 1
                    out[t, j] = s
                elif s <= -entry_th:
                    active_dir = -1
                    out[t, j] = s
            elif active_dir == 1:
                if s <= -entry_th:
                    active_dir = -1
                    out[t, j] = s
                elif s < exit_th:
                    active_dir = 0
                    out[t, j] = 0.0
                else:
                    out[t, j] = s
            else:
                if s >= entry_th:
                    active_dir = 1
                    out[t, j] = s
                elif s > -exit_th:
                    active_dir = 0
                    out[t, j] = 0.0
                else:
                    out[t, j] = s
    return pd.DataFrame(out, index=sig_df.index, columns=sig_df.columns)


def compute_cost_veto_decision(
    curr_lots: int,
    cand_lots: int,
    tick_size: float,
    median60_atr20: float,
    tau: float = 0.30,
    roundtrip_ticks: float = 8.0,
) -> int:
    """
    先验微结构滑点/ATR 门禁：
    当 roundtrip_ticks * tick_size / median60_atr20 > tau 时：
      - 拦截新开仓与同向加仓；
      - 反手拆单：仅平旧仓归零，不开反向新仓；
      - 平仓与减仓永不拦截，确保退出风控通道畅通。
    """
    if np.isnan(median60_atr20) or median60_atr20 <= 0:
        return cand_lots
    if (roundtrip_ticks * tick_size) / median60_atr20 <= tau:
        return cand_lots

    if curr_lots == 0 and cand_lots != 0:
        return 0
    if curr_lots != 0 and np.sign(cand_lots) == np.sign(curr_lots) and abs(cand_lots) > abs(curr_lots):
        return curr_lots
    if curr_lots != 0 and cand_lots != 0 and np.sign(cand_lots) != np.sign(curr_lots):
        return 0
    return cand_lots


def compute_signed_corr_penalties(
    weights_sector: np.ndarray,
    returns_window: np.ndarray,
    lam: float = 0.70,
    shrink: float = 0.25,
) -> np.ndarray:
    """
    板块内带符号同向相关性去拥挤（只罚同向正相关拥挤，绝不罚板块内多空对冲）：
      a_ij = max(0, sgn(w_i * w_j) * rho_ij)
      penalty_i = 1 / sqrt(1 + lam * sum_{j != i} a_ij)
    释放的风险预算直接闲置，不强行再分配。
    """
    k = len(weights_sector)
    if k < 2:
        return np.ones(k, dtype=float)

    stds = np.std(returns_window, axis=0)
    valid_col = stds > 1e-8
    corr_m = np.eye(k)
    if np.sum(valid_col) >= 2:
        c_raw = np.nan_to_num(np.corrcoef(returns_window[:, valid_col], rowvar=False), nan=0.0)
        c_shrunk = (1.0 - shrink) * c_raw + shrink * np.eye(c_raw.shape[0])
        v_idx = np.where(valid_col)[0]
        for a_i, ia in enumerate(v_idx):
            for b_i, ib in enumerate(v_idx):
                corr_m[ia, ib] = c_shrunk[a_i, b_i]

    sgn = np.sign(weights_sector)
    penalties = np.ones(k, dtype=float)
    for a_i in range(k):
        if sgn[a_i] == 0:
            continue
        crowd_sum = 0.0
        for b_i in range(k):
            if a_i == b_i or sgn[b_i] == 0:
                continue
            same_corr = sgn[a_i] * sgn[b_i] * corr_m[a_i, b_i]
            if same_corr > 0:
                crowd_sum += same_corr
        penalties[a_i] = 1.0 / np.sqrt(1.0 + lam * crowd_sum)
    return penalties


def compute_stop_risk_cap(
    cand_lots: int,
    equity: float,
    atr20_raw: float,
    multiplier: float,
    stop_risk_pct: float = 0.025,
    stop_atr_mult: float = 3.5,
) -> int:
    """单笔硬止损预算封顶：确保单品种 3.5*ATR20 止损亏损 <= equity * stop_risk_pct。"""
    if cand_lots == 0 or np.isnan(atr20_raw) or atr20_raw <= 0 or multiplier <= 0:
        return cand_lots
    risk_per_lot = stop_atr_mult * atr20_raw * multiplier
    max_lots = int(np.floor((stop_risk_pct * equity) / risk_per_lot))
    if abs(cand_lots) > max_lots:
        return int(np.sign(cand_lots) * max_lots)
    return cand_lots


def block_bootstrap_ci(
    daily_returns: pd.Series,
    block_size: int = 60,
    n_boot: int = 1000,
    seed: int = 42,
) -> Dict[str, float]:
    """60 日区块重抽样（保留收益自相关与波动聚类），输出 CAGR 与 Sharpe 的 90% 置信区间。"""
    arr = daily_returns.dropna().values.astype(float)
    n = len(arr)
    if n < block_size:
        return {"cagr_p05": 0.0, "cagr_p50": 0.0, "cagr_p95": 0.0, "sr_p05": 0.0, "sr_p50": 0.0}
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(n / block_size))
    max_start = n - block_size + 1
    cagrs = np.zeros(n_boot)
    srs = np.zeros(n_boot)
    for b in range(n_boot):
        starts = rng.integers(0, max_start, size=n_blocks)
        sample = np.concatenate([arr[s:s + block_size] for s in starts])[:n]
        eq = np.prod(1.0 + sample)
        cagrs[b] = (eq ** (252.0 / n) - 1.0) * 100.0 if eq > 0 else -100.0
        sd = np.std(sample, ddof=1)
        srs[b] = (np.mean(sample) / sd) * np.sqrt(252.0) if sd > 1e-12 else 0.0
    return {
        "cagr_p05": float(np.percentile(cagrs, 5)),
        "cagr_p50": float(np.percentile(cagrs, 50)),
        "cagr_p95": float(np.percentile(cagrs, 95)),
        "sr_p05": float(np.percentile(srs, 5)),
        "sr_p50": float(np.percentile(srs, 50)),
    }
