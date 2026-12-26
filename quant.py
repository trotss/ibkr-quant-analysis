"""Análisis cuantitativo (portado de cartera.ipynb). Sin dependencias de IBKR ni Flask."""
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import dendrogram, linkage
from scipy.optimize import minimize
from scipy.spatial.distance import squareform
from scipy.stats import linregress, t

import config

TD = config.TRADING_DAYS
MIN_OBS = 60


def _cagr(r):
    return (1 + r).prod() ** (TD / len(r)) - 1


def _drawdown(r):
    curve = (1 + r).cumprod()
    peak = curve.cummax().clip(lower=1.0)       # el capital inicial cuenta como máximo
    return curve / peak - 1


def _sortino(r, rf):
    downside = np.sqrt((np.minimum(r - rf / TD, 0) ** 2).mean()) * np.sqrt(TD)
    return (_cagr(r) - rf) / downside if downside > 0 else np.nan


def _optimise(mu, cov, rf):
    """Máximo Sharpe y mínima varianza, solo posiciones largas."""
    n = len(mu)
    vol = lambda w: np.sqrt(max(w @ cov @ w, 1e-16))
    kw = dict(method="SLSQP", bounds=[(0, 1)] * n,
              constraints={"type": "eq", "fun": lambda w: w.sum() - 1},
              options={"maxiter": 500, "ftol": 1e-12})
    starts = [np.full(n, 1 / n), *np.eye(n)]
    best = lambda f: min((minimize(f, x0, **kw) for x0 in starts), key=lambda s: s.fun).x
    return best(lambda w: -(w @ mu - rf) / vol(w)), best(vol)


def _risk_parity(cov):
    n = len(cov)
    def loss(w):
        v = w @ cov @ w
        return 1e3 * ((w * (cov @ w) / v - 1 / n) ** 2).sum()
    start = 1 / np.sqrt(np.diag(cov))
    return minimize(loss, start / start.sum(), method="SLSQP", bounds=[(1e-6, 1)] * n,
                    constraints={"type": "eq", "fun": lambda w: w.sum() - 1},
                    options={"maxiter": 1000, "ftol": 1e-12}).x


def _allocation(holdings, cash, key):
    """Exposición (valor absoluto) agrupada; la caja positiva cuenta como un grupo más."""
    out = {}
    for h in holdings:
        name = h[key] + (" (corto)" if h["value"] < 0 else "")
        out[name] = out.get(name, 0) + abs(h["value"])
    if cash and cash > 0:
        out["Liquidez"] = out.get("Liquidez", 0) + cash
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _performance(prices, positions):
    """Rentabilidad y riesgo reciente de cada posición, en divisa base."""
    bench = prices["__bench__"].dropna().pct_change()
    rows = []
    for p in positions:
        s = prices[p["symbol"]].dropna()
        ret = lambda n: s.iloc[-1] / s.iloc[-n - 1] - 1 if len(s) > n else None
        prev_year = s[s.index.year < s.index[-1].year]
        both = pd.concat([s.pct_change(), bench], axis=1).dropna().tail(TD)
        cost = p["value"] - p["pnl"]
        rows.append({"symbol": p["symbol"], "sector": p["sector"],
                     "pnl": p["pnl"], "pnl_pct": p["pnl"] / abs(cost) if cost else None,
                     "m1": ret(21), "m3": ret(63), "y1": ret(TD),
                     "ytd": s.iloc[-1] / prev_year.iloc[-1] - 1 if len(prev_year) else None,
                     "off_high": s.iloc[-1] / s.tail(TD).max() - 1,
                     "vol": both.iloc[:, 0].std() * np.sqrt(TD),
                     "beta": both.cov().iloc[0, 1] / both.iloc[:, 1].var()})
    return rows


def analyse(snap: dict, rf: float, basis: str = "positions", drift: str = "historical") -> dict:
    prices = snap["prices"]
    positions = snap["positions"]
    names = [p["symbol"] for p in positions]
    warnings = list(snap["warnings"])

    common = prices.dropna()
    if len(common) <= MIN_OBS:
        first = prices[names].apply(lambda s: s.first_valid_index())
        raise ValueError(f"Solo hay {len(common)} días comunes (mínimo {MIN_OBS}). "
                         f"El histórico más corto es el de {first.idxmax()}.")
    first = prices.apply(lambda s: s.first_valid_index())
    if (first.max() - first.min()).days > 10:
        who = first.idxmax()
        warnings.append(f"La ventana empieza el {common.index[0]:%d/%m/%Y} porque {who} no tiene datos anteriores.")

    returns = common.pct_change().dropna()
    R, bench = returns[names], returns["__bench__"]

    values = np.array([p["value"] for p in positions])
    if basis == "netliq":
        denom = snap["net_liq"]
    else:
        denom = values.sum()
        if denom <= 0.2 * np.abs(values).sum():   # cartera casi neutral: usar exposición bruta
            denom = np.abs(values).sum()
            warnings.append("Cartera largo/corto casi neutral: pesos calculados sobre la exposición bruta.")
    if denom <= 0:
        raise ValueError("El patrimonio base para los pesos no es positivo.")
    w = values / denom
    # Con base patrimonio, el resto es efectivo (o préstamo) con rentabilidad 0.
    port = R @ w
    if (port <= -1).any():
        raise ValueError("La cartera reconstruida pierde más del 100% en un día; usa la base 'posiciones'.")

    cov = R.cov().values * TD
    mu = R.mean().values * TD
    var_p = w @ cov @ w
    vol_p, vol_b = np.sqrt(var_p), bench.std() * np.sqrt(TD)
    cagr_p, cagr_b = _cagr(port), _cagr(bench)
    dd_p, dd_b = _drawdown(port), _drawdown(bench)
    sharpe_p, sharpe_b = (cagr_p - rf) / vol_p, (cagr_b - rf) / vol_b

    reg = linregress(bench - rf / TD, port - rf / TD)   # CAPM sobre excesos de retorno
    beta = reg.slope
    alpha = (1 + reg.intercept) ** TD - 1
    alpha_p = 2 * t.sf(abs(reg.intercept / reg.intercept_stderr), len(port) - 2)

    var95 = np.percentile(port, 5)
    cvar95 = port[port <= var95].mean()
    div_ratio = (np.abs(w) @ np.sqrt(np.diag(cov))) / vol_p
    calmar = cagr_p / abs(dd_p.min()) if dd_p.min() < 0 else np.nan
    tail = abs(np.percentile(port, 95) / var95) if var95 else np.nan

    # Contribución al riesgo y al retorno
    mcr = cov @ w / vol_p
    pcr = w * mcr / vol_p
    cagr_i = _cagr(R)
    breakdown = [{"symbol": n, "weight": w[i], "cagr": cagr_i.iloc[i], "ret_contrib": w[i] * cagr_i.iloc[i],
                  "vol": np.sqrt(cov[i, i]), "mcr": mcr[i], "pcr": pcr[i]} for i, n in enumerate(names)]

    # Rolling Sharpe
    win = config.ROLLING_WINDOW
    roll = (port.rolling(win).mean() * TD - rf) / (port.rolling(win).std() * np.sqrt(TD))

    # Frontera eficiente (retorno aritmético en nube, óptimos y cartera actual)
    rng = np.random.default_rng(42)
    frontier = optimal = None
    if len(names) >= 2:
        rw = rng.dirichlet(np.ones(len(names)), config.NUM_PORTFOLIOS)
        f_ret = rw @ mu
        f_vol = np.sqrt(np.einsum("ij,jk,ik->i", rw, cov, rw))
        msr, gmv = _optimise(mu, cov, rf)
        point = lambda x: (float(np.sqrt(x @ cov @ x)), float(x @ mu))
        frontier = {"vol": f_vol, "ret": f_ret, "sharpe": (f_ret - rf) / f_vol,
                    "current": point(w), "msr": point(msr), "gmv": point(gmv)}
        parity = _risk_parity(cov)
        # Importes a comprar (+) o vender (-) manteniendo el total hoy invertido
        total = values.sum()
        optimal = [{"symbol": n, "current": w[i], "msr": msr[i], "gmv": gmv[i], "rp": parity[i],
                    "d_msr": msr[i] * total - values[i], "d_gmv": gmv[i] * total - values[i],
                    "d_rp": parity[i] * total - values[i]} for i, n in enumerate(names)]

    # Estrés: 5 peores días del benchmark
    worst = bench.nsmallest(5).index
    stress = [{"date": d, "bench": bench[d], "port": port[d], "assets": R.loc[d].tolist()} for d in worst]

    # Clustering jerárquico
    corr = R.corr()
    dendro = None
    if len(names) >= 3:
        dist = np.sqrt(np.clip(0.5 * (1 - corr.values), 0, None))
        np.fill_diagonal(dist, 0)
        dendro = dendrogram(linkage(squareform(dist, checks=False), method="ward"), labels=names, no_plot=True)

    # Monte Carlo con t-Student sobre log-retornos
    logr = np.log1p(port)
    nu, loc, scale = t.fit(logr)
    if drift == "zero":
        loc = 0.0
    nu = max(nu, 2.5)
    sims = loc + scale * np.random.default_rng(42).standard_t(nu, size=(TD, config.NUM_SIMULATIONS))
    sims = np.clip(sims, -0.7, 0.7)               # evita que las colas extremas dominen
    capital = snap["net_liq"] if basis == "netliq" else float(denom)
    paths = capital * np.exp(np.vstack([np.zeros(config.NUM_SIMULATIONS), sims.cumsum(axis=0)]))
    bands = {q: np.percentile(paths, q, axis=1) for q in (10, 25, 50, 75, 90)}
    mc = {"bands": bands, "capital": capital, "prob_loss": float((paths[-1] < capital).mean()),
          "final": {q: float(bands[q][-1]) for q in (10, 50, 90)}}

    pct, num = "{:.2%}".format, "{:.2f}".format
    scorecard = [
        ("CAGR anualizado", pct(cagr_p), pct(cagr_b), "OK" if cagr_p > cagr_b else "Aviso", cagr_p > cagr_b),
        ("Volatilidad anual", pct(vol_p), pct(vol_b), "OK" if vol_p < .25 else "Riesgo alto (> 25%)", vol_p < .25),
        ("Sharpe", num(sharpe_p), num(sharpe_b), "Saludable" if sharpe_p > 1 else "Mejorable (< 1)", sharpe_p > 1),
        ("Sortino", num(_sortino(port, rf)), num(_sortino(bench, rf)),
         "Excelente" if _sortino(port, rf) > 1.5 else "Moderado", _sortino(port, rf) > 1.5),
        ("Calmar (CAGR / Max DD)", num(calmar), num(cagr_b / abs(dd_b.min())),
         "Resiliente" if calmar > .5 else "Atención", calmar > .5),
        ("Beta vs benchmark", num(beta), "1.00", "Agresiva" if beta > 1.2 else "Moderada", beta <= 1.2),
        ("Max drawdown", pct(dd_p.min()), pct(dd_b.min()),
         "Controlado" if dd_p.min() > -.2 else "Caída > 20%", dd_p.min() > -.2),
        ("Diversification ratio", num(div_ratio), "1.00",
         "Diversificada" if div_ratio > 1.15 else "Baja", div_ratio > 1.15),
        ("VaR 95% diario", pct(var95), pct(np.percentile(bench, 5)),
         "Estándar" if var95 > -.03 else "Elevado", var95 > -.03),
        ("Tail ratio", num(tail), "-", "Asimetría positiva" if tail >= 1 else "Asimetría negativa", tail >= 1),
    ]

    for row in breakdown:                        # reparto del VaR histórico en dinero
        row["var_money"] = row["pcr"] * -var95 * capital
    perf = _performance(prices, positions)
    exposure = np.array([p["value"] for p in positions])
    betas = np.array([r["beta"] for r in perf])
    scenarios = [{"shock": s, "pnl": float(exposure @ betas) * s,
                  "pct": float(exposure @ betas) * s / capital} for s in (-0.05, -0.10, -0.20, 0.10)]

    holdings, summary = snap["holdings"], snap["summary"]
    cash = summary.get("TotalCashValue")
    allocation = {title: _allocation(holdings, cash, key) for title, key in
                  (("positions", "symbol"), ("sector", "sector"), ("currency", "currency"), ("kind", "kind"))}
    gross = np.array(sorted((abs(h["value"]) for h in holdings), reverse=True))
    share = gross / gross.sum()
    concentration = {"top1": share[0], "top3": share[:3].sum(), "hhi": (share ** 2).sum(),
                     "effective": 1 / (share ** 2).sum(), "count": len(share)}
    monthly = (1 + port).resample("ME").prod() - 1

    return {"perf": perf, "scenarios": scenarios, "allocation": allocation, "concentration": concentration,
            "monthly": monthly, "money": {"var": -var95 * capital, "cvar": -cvar95 * capital},
            "pnl_total": sum(h["pnl"] for h in holdings), "names": names, "weights": w, "port": port, "bench": bench, "corr": corr, "dd_p": dd_p, "dd_b": dd_b,
            "rolling": roll.dropna(), "sharpe": sharpe_p, "scorecard": scorecard, "breakdown": breakdown,
            "frontier": frontier, "optimal": optimal, "stress": stress, "dendro": dendro, "mc": mc,
            "capm": {"alpha": alpha, "beta": beta, "r2": reg.rvalue ** 2, "p": alpha_p},
            "var": var95, "cvar": cvar95, "warnings": warnings,
            "start": returns.index[0], "end": returns.index[-1], "obs": len(returns)}
