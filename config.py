"""Configuración. Todo se puede sobrescribir con variables de entorno."""
import os

# --- Conexión TWS / IB Gateway ---
# TWS real: 7496 | TWS paper: 7497 | Gateway real: 4001 | Gateway paper: 4002
IB_HOST = os.getenv("IB_HOST", "127.0.0.1")
IB_PORT = int(os.getenv("IB_PORT", "7496"))
IB_CLIENT_ID = int(os.getenv("IB_CLIENT_ID", "17"))
IB_ACCOUNT = os.getenv("IB_ACCOUNT", "U99999999") # Pon el tuyo si tienes varias cuentas

# --- Análisis (los tres primeros también se cambian desde la web) ---
BENCHMARK = os.getenv("BENCHMARK", "SPY")       # ETF en USD vía SMART
START_DATE = os.getenv("START_DATE", "2024-03-25")
RISK_FREE_RATE = float(os.getenv("RISK_FREE_RATE", "0.04"))
TRADING_DAYS = 252
ROLLING_WINDOW = 60
NUM_PORTFOLIOS = 5000
NUM_SIMULATIONS = 10000

# Si IBKR no devuelve histórico de una acción en USD (p. ej. sin suscripción de
# datos), usar Yahoo Finance como respaldo. La web avisa cuando ocurre.
YF_FALLBACK = os.getenv("YF_FALLBACK", "0") == "1"

WEB_PORT = int(os.getenv("WEB_PORT", "5000"))
