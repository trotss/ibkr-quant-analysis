"""Web de análisis cuantitativo de la cartera de Interactive Brokers.

    python app.py          # datos reales de TWS / IB Gateway
    python app.py --demo   # datos sintéticos, sin IBKR
"""
import datetime as dt
import sys
import threading

import pandas as pd
from flask import Flask, Response, render_template, request
from plotly.offline import get_plotlyjs

import charts
import config
import demo
import ibkr
import quant

app = Flask(__name__)
app.config["DEMO"] = "--demo" in sys.argv
_lock = threading.Lock()          # una sola conexión a TWS a la vez
_cache = {}


@app.get("/plotly.js")
def plotly_js():                   # servido en local: no depende de ninguna CDN
    return Response(get_plotlyjs(), mimetype="application/javascript", headers={"Cache-Control": "max-age=86400"})


@app.get("/export.csv")
def export():
    """Última lectura de posiciones en CSV."""
    if not _cache:
        return Response("Carga primero la página principal.", status=404)
    snap = max(_cache.values(), key=lambda s: s["fetched"])
    csv = pd.DataFrame(snap["holdings"]).to_csv(index=False, sep=";", decimal=",")
    return Response("\ufeff" + csv, mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=posiciones.csv"})


@app.get("/")
def index():
    form = {"start": request.args.get("start", config.START_DATE),
            "benchmark": request.args.get("benchmark", config.BENCHMARK).strip().upper(),
            "rf": request.args.get("rf", f"{config.RISK_FREE_RATE * 100:g}"),
            "basis": request.args.get("basis", "positions"),
            "drift": request.args.get("drift", "historical")}
    try:
        start = dt.date.fromisoformat(form["start"])
        rf = float(form["rf"].replace(",", ".")) / 100
        with _lock:
            key = (start, form["benchmark"])
            if key not in _cache or request.args.get("refresh"):
                source = demo if app.config["DEMO"] else ibkr
                snap = source.fetch_snapshot(start, form["benchmark"])
                snap["fetched"] = dt.datetime.now()
                _cache[key] = snap
            snap = _cache[key]
        a = quant.analyse(snap, rf, form["basis"], form["drift"])
    except (ibkr.IBKRError, ValueError) as e:
        return render_template("index.html", form=form, error=str(e))
    except Exception as e:
        app.logger.exception("Error inesperado")
        return render_template("index.html", form=form, error=f"Error inesperado: {e!r}")
    return render_template("index.html", form=form, error=None, s=snap, a=a,
                           figs=charts.build(a, form["benchmark"], snap["base"]))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=config.WEB_PORT, debug=False)   # solo accesible desde tu equipo
