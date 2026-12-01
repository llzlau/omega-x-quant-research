"""
Module: framework.causal_roll_stitcher
Business Role: 严格因果的期货主力合约换月清洗与真实近远月年化展期率(Carry)计算开源模块
Design Principles:
  1. 单调向前换月：仅当远月合约持仓量 > 当前主力 1.05x 且交割月严格更远时切换，杜绝反复横跳
  2. 零跳空收益：换月当日用旧合约走完收益，次日切换新合约，并标记 is_roll_day 供回测扣减双边移仓成本
  3. 双轨解耦：保留未复权原始价(open_raw/close_raw)算手数/保证金，乘法累乘 ret_1d 得严格正数复权价 close_adj
  4. 同步因果计算近远月年化展期率：ln(P_near / P_far) * (12 / delta_months)
"""

from __future__ import annotations

import re
from typing import Optional

import numpy as np
import pandas as pd


def parse_contract_ym(code: str) -> Optional[int]:
    """解析标准 4 位年月合约代码（如 RB2505 -> 202505），无法解析返回 None。"""
    m = re.search(r"(\d{4})$", str(code).upper())
    if not m:
        return None
    yy, mm = int(m.group(1)[:2]), int(m.group(1)[2:])
    if not (1 <= mm <= 12):
        return None
    yyyy = 2000 + yy if yy < 80 else 1900 + yy
    return yyyy * 100 + mm


def month_diff(ym1: int, ym2: int) -> int:
    y1, m1 = divmod(ym1, 100)
    y2, m2 = divmod(ym2, 100)
    return (y2 - y1) * 12 + (m2 - m1)


def stitch_dominant_and_carry(
    contracts_df: pd.DataFrame,
    roll_oi_ratio: float = 1.05,
) -> pd.DataFrame:
    """
    输入单个品种的全量逐合约日线表 contracts_df，必含列：
      ['date', 'contract', 'open', 'high', 'low', 'close', 'volume', 'hold']
    返回严格因果清洗后的主力连续 DataFrame（含原始价、乘法复权价、换月标记与近远月年化展期率）。
    """
    df = contracts_df.copy()
    df["date"] = pd.to_datetime(df["date"])
    df["ym"] = df["contract"].map(parse_contract_ym)
    df = df.dropna(subset=["ym", "open", "high", "low", "close"])
    df = df[df["close"] > 0].copy()
    df["ym"] = df["ym"].astype(int)
    if df.empty:
        return pd.DataFrame()

    dates = sorted(df["date"].unique())
    by_date = {d: g.set_index("contract") for d, g in df.groupby("date")}

    rows = []
    curr_c: Optional[str] = None
    prev_close_same: Optional[float] = None

    for d in dates:
        g = by_date[d]
        if curr_c is None or curr_c not in g.index:
            curr_c = str(g["hold"].idxmax())
            bar = g.loc[curr_c]
            ret_1d = 0.0
            next_c = curr_c
        else:
            best_c = str(g["hold"].idxmax())
            bar = g.loc[curr_c]
            ret_1d = (float(bar["close"]) / prev_close_same - 1.0) if (prev_close_same and prev_close_same > 0) else 0.0
            # 单调向前换月：交割月严格更远 且 持仓量超过 roll_oi_ratio 倍
            if int(g.loc[best_c, "ym"]) > int(bar["ym"]) and float(g.loc[best_c, "hold"]) > float(bar["hold"]) * roll_oi_ratio:
                next_c = best_c
            else:
                next_c = curr_c

        # 严格因果计算当日年化展期率 carry_raw
        carry_val = np.nan
        cur_ym = int(bar["ym"])
        cur_px = float(bar["close"])
        far_df = g[(g["ym"] > cur_ym) & (g["hold"] > 0) & (g["close"] > 0)]
        if not far_df.empty:
            fc = far_df["hold"].idxmax()
            dm = month_diff(cur_ym, int(far_df.loc[fc, "ym"]))
            if dm >= 1:
                carry_val = float(np.log(cur_px / float(far_df.loc[fc, "close"])) * (12.0 / dm))
        else:
            near_df = g[(g["ym"] < cur_ym) & (g["hold"] > 0) & (g["close"] > 0)]
            if not near_df.empty:
                nc = near_df["hold"].idxmax()
                dm = month_diff(int(near_df.loc[nc, "ym"]), cur_ym)
                if dm >= 1:
                    carry_val = float(np.log(float(near_df.loc[nc, "close"]) / cur_px) * (12.0 / dm))

        rows.append({
            "date": d,
            "contract": curr_c,
            "open_raw": float(bar["open"]),
            "high_raw": float(bar["high"]),
            "low_raw": float(bar["low"]),
            "close_raw": cur_px,
            "volume": float(bar["volume"]),
            "hold": float(bar["hold"]),
            "ret_1d": float(np.clip(ret_1d, -0.25, 0.25)),
            "carry_raw": float(np.clip(carry_val, -1.5, 1.5)) if pd.notna(carry_val) else np.nan,
        })

        if next_c != curr_c:
            curr_c = next_c
            prev_close_same = float(g.loc[curr_c, "close"]) if curr_c in g.index else None
        else:
            prev_close_same = cur_px

    out = pd.DataFrame(rows).set_index("date").sort_index()
    # 乘法后复权（严格正数，彻底杜绝加法复权负价格灾难）
    out["close_adj"] = (1.0 + out["ret_1d"]).cumprod() * out["close_raw"].iloc[0]
    same_c = out["contract"] == out["contract"].shift(1)
    out["is_roll_day"] = (~same_c).astype(int)
    out["overnight_ret"] = np.where(same_c, out["open_raw"] / out["close_raw"].shift(1) - 1.0, 0.0)
    out["intraday_ret"] = np.where(out["open_raw"] > 0, out["close_raw"] / out["open_raw"] - 1.0, 0.0)
    return out
