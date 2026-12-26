"""Cartera sintética para probar la web sin TWS. Los datos son INVENTADOS."""
import datetime as dt

import numpy as np
import pandas as pd


def fetch_snapshot(start: dt.date, benchmark: str) -> dict:
    rng = np.random.default_rng(7)
    idx = pd.bdate_range(start, dt.date.today() - dt.timedelta(days=1))
    mkt = rng.normal(0.0006, 0.010, len(idx))
    names = ["DEMO_A", "DEMO_B", "DEMO_C", "DEMO_D", "DEMO_E"]
    betas, idio = [2.0, 1.6, 1.1, 0.8, 1.3], [0.04, 0.025, 0.015, 0.012, 0.02]
    prices = pd.DataFrame(
        {n: 100 * np.cumprod(1 + np.clip(b * mkt + rng.normal(0.0002, s, len(idx)), -0.5, None))
         for n, b, s in zip(names, betas, idio)}, index=idx)
    prices["__bench__"] = 500 * np.cumprod(1 + mkt)
    qty = [40, 25, 60, 80, 30]
    positions = [{"symbol": n, "currency": "EUR", "quantity": q, "price": float(prices[n].iloc[-1]),
                  "value": float(q * prices[n].iloc[-1]), "pnl": float(q * (prices[n].iloc[-1] - 100))}
                 for n, q in zip(names, qty)]
    total = sum(p["value"] for p in positions)
    sectors = ["Technology", "Technology", "Financial", "Energy", "ETF"]
    for p, s in zip(positions, sectors):
        p["sector"], p["avg_cost"] = s, 100.0
    holdings = [{"symbol": p["symbol"], "type": "STK", "currency": c, "value": p["value"], "sector": p["sector"],
                 "kind": "ETF" if p["sector"] == "ETF" else "Acciones", "pnl": p["pnl"]}
                for p, c in zip(positions, ["USD", "USD", "EUR", "EUR", "USD"])]
    summary = {"TotalCashValue": total * 0.08, "BuyingPower": total * 0.3, "MaintMarginReq": total * 0.25, "Cushion": 0.7}
    return {"account": "DEMO", "holdings": holdings, "summary": summary, "base": "EUR", "net_liq": total * 1.08, "positions": positions,
            "excluded": [], "warnings": ["MODO DEMO: datos sintéticos, no son tu cartera."],
            "prices": prices}
