"""Lectura de posiciones e históricos con la TWS API (ib_async). Solo lectura."""
import asyncio
import datetime as dt
import math

import pandas as pd
from ib_async import IB, Contract, Forex, Stock, StartupFetch

import config


class IBKRError(RuntimeError):
    """Error con un mensaje apto para mostrar en la web."""


def _duration(start: dt.date) -> str:
    days = (dt.date.today() - start).days + 7
    return f"{days} D" if days <= 365 else f"{math.ceil(days / 365)} Y"


def _series(bars, start: dt.date) -> pd.Series:
    s = pd.Series({pd.Timestamp(b.date): float(b.close) for b in bars}, dtype=float)
    if s.empty:
        return s
    s = s.sort_index()
    today = pd.Timestamp(dt.date.today())          # descarta la barra de hoy (incompleta)
    return s[(s.index >= pd.Timestamp(start)) & (s.index < today) & (s > 0)]


def _history(ib: IB, contract, start: dt.date, what: str) -> pd.Series:
    bars = ib.reqHistoricalData(
        contract, endDateTime="", durationStr=_duration(start), barSizeSetting="1 day",
        whatToShow=what, useRTH=what != "MIDPOINT", formatDate=1, timeout=60)
    return _series(bars, start)


def _yahoo(symbol: str, start: dt.date) -> pd.Series:
    import yfinance as yf
    data = yf.download(symbol.replace(" ", "-"), start=start, end=dt.date.today(),
                       auto_adjust=True, progress=False)
    if data.empty:
        return pd.Series(dtype=float)
    close = data["Close"]
    close = close.iloc[:, 0] if isinstance(close, pd.DataFrame) else close
    close.index = close.index.tz_localize(None)
    return close.dropna()


def _asset_history(ib, contract, currency, start, warnings) -> pd.Series:
    """Precios ajustados (splits y dividendos) con respaldo opcional."""
    s = _history(ib, contract, start, "ADJUSTED_LAST")
    if s.empty and config.YF_FALLBACK and currency == "USD":
        s = _yahoo(contract.symbol, start)
        if not s.empty:
            warnings.append(f"{contract.symbol}: histórico tomado de Yahoo Finance (IBKR no lo devolvió).")
    return s


def _fx_history(ib, currency: str, base: str, start: dt.date) -> pd.Series:
    """Unidades de la divisa base por 1 unidad de `currency`."""
    for pair, invert in ((currency + base, False), (base + currency, True)):
        fx = Forex(pair)
        if ib.qualifyContracts(fx)[0] is None:
            continue
        s = _history(ib, fx, start, "MIDPOINT")
        if not s.empty:
            return 1 / s if invert else s
    raise IBKRError(f"No se pudo obtener el tipo de cambio {currency}/{base}.")


def _classify(ib, contract) -> tuple[str, str]:
    """Sector y tipo de instrumento según IBKR."""
    kinds = {"STK": "Acciones", "OPT": "Opciones", "FUT": "Futuros", "BOND": "Bonos", "CASH": "Divisas"}
    kind = kinds.get(contract.secType, contract.secType)
    try:
        d = ib.reqContractDetails(Contract(conId=contract.conId))[0]
    except Exception:
        return "Sin clasificar", kind
    if d.stockType == "ETF":
        return "ETF", "ETF"
    return d.industry or "Sin clasificar", kind


def fetch_snapshot(start: dt.date, benchmark: str) -> dict:
    """Devuelve posiciones, patrimonio y precios diarios en la divisa base."""
    asyncio.set_event_loop(loop := asyncio.new_event_loop())   # Flask usa otros hilos
    ib = IB()
    try:
        try:
            ib.connect(config.IB_HOST, config.IB_PORT, clientId=config.IB_CLIENT_ID,
                       readonly=True, account=config.IB_ACCOUNT, timeout=15,
                       fetchFields=StartupFetch.POSITIONS | StartupFetch.ACCOUNT_UPDATES)
        except Exception as e:
            raise IBKRError(
                f"No se pudo conectar a TWS/Gateway en {config.IB_HOST}:{config.IB_PORT} ({e!r}). "
                "Comprueba que está abierto y que la API está activada.") from e
        return _collect(ib, start, benchmark)
    finally:
        ib.disconnect()
        loop.close()


def _collect(ib: IB, start: dt.date, benchmark: str) -> dict:
    accounts = ib.managedAccounts()
    account = config.IB_ACCOUNT or (accounts[0] if len(accounts) == 1 else "")
    if not account:
        raise IBKRError(f"Tienes varias cuentas ({', '.join(accounts)}). Define IB_ACCOUNT.")

    values = ib.accountValues(account)
    nlv = next((v for v in values if v.tag == "NetLiquidation" and v.currency != "BASE"), None)
    if nlv is None:
        raise IBKRError("La cuenta no ha enviado el patrimonio neto (NetLiquidation).")
    base, net_liq = nlv.currency, float(nlv.value)
    fx_now = {v.currency: float(v.value) for v in values if v.tag == "ExchangeRate"}

    def account_value(tag):
        v = next((v for v in values if v.tag == tag and v.currency in (base, "")), None)
        try:
            return float(v.value)
        except (AttributeError, ValueError):
            return None

    summary = {k: account_value(k) for k in ("TotalCashValue", "BuyingPower", "MaintMarginReq", "Cushion")}
    holdings = []
    positions, excluded, warnings, series, currencies = [], [], [], {}, {}
    for item in ib.portfolio(account):
        c, qty = item.contract, float(item.position or 0)
        if qty == 0:
            continue
        rate = 1.0 if c.currency == base else fx_now.get(c.currency)
        if rate is None:
            raise IBKRError(f"Falta el tipo de cambio actual de {c.currency}.")
        value = float(item.marketValue) * rate
        label = c.localSymbol or c.symbol
        sector, kind = _classify(ib, c)
        holdings.append({"symbol": label, "type": c.secType, "currency": c.currency, "value": value,
                         "sector": sector, "kind": kind, "pnl": float(item.unrealizedPNL or 0) * rate})
        if c.secType != "STK":
            excluded.append({"symbol": label, "type": c.secType, "value": value,
                             "reason": "solo se analizan acciones y ETF"})
            continue
        if label in series:                      # mismo ticker en otra divisa/mercado
            label = f"{label} ({c.currency})"

        contract = Contract(conId=c.conId, exchange="SMART")
        if ib.qualifyContracts(contract)[0] is None:
            contract = c
        s = _asset_history(ib, contract, c.currency, start, warnings)
        if s.empty:
            excluded.append({"symbol": label, "type": c.secType, "value": value,
                             "reason": "sin histórico (revisa la suscripción de datos)"})
            continue
        series[label], currencies[label] = s, c.currency
        positions.append({"symbol": label, "currency": c.currency, "quantity": qty,
                          "price": float(item.marketPrice), "value": value,
                          "pnl": float(item.unrealizedPNL or 0) * rate,
                          "avg_cost": float(item.averageCost or 0), "sector": sector})

    if not positions:
        raise IBKRError("No hay posiciones en acciones/ETF con histórico que analizar.")

    bench = Stock(benchmark, "SMART", "USD")
    if ib.qualifyContracts(bench)[0] is None:
        raise IBKRError(f"Benchmark no reconocido: {benchmark}")
    b = _asset_history(ib, bench, "USD", start, warnings)
    if b.empty:
        raise IBKRError(f"Sin histórico del benchmark {benchmark}.")

    prices = pd.DataFrame(series)
    prices["__bench__"] = b
    prices = prices.sort_index().ffill(limit=5)  # festivos distintos entre mercados

    # Convertir a la divisa base para que la rentabilidad incluya el riesgo de divisa
    currencies["__bench__"] = "USD"
    for cur in sorted(set(currencies.values()) - {base}):
        fx = _fx_history(ib, cur, base, start).reindex(prices.index, method="ffill")
        cols = [k for k, v in currencies.items() if v == cur]
        prices[cols] = prices[cols].mul(fx, axis=0)

    return {"account": account, "base": base, "net_liq": net_liq, "positions": positions,
            "excluded": excluded, "warnings": warnings, "holdings": holdings, "summary": summary, "prices": prices}
