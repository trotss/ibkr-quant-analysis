"""Gráficos Plotly (paleta segura para daltonismo)."""
import plotly.graph_objects as go

BLUE, ORANGE, AQUA, GRAY, RED = "#257de0", "#f47230", "#00b894", "#9a9a96", "#ec4647"
DIVERGING = [[0, "#257de0"], [0.5, "#eeeeec"], [1, "#ec4647"]]


def _fig(traces, height=360, **layout):
    fig = go.Figure(traces)
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=55, r=20, t=30, b=45),
                      legend=dict(orientation="h", y=1.12, x=0), font=dict(color="#333"), **layout)
    return fig


def _line(x, y, name, color, **kw):
    line = dict(color=color, width=2, dash=kw.pop("dash", None))
    return go.Scatter(x=x, y=y, name=name, mode="lines", line=line, **kw)


PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


def _donut(groups: dict):
    items = list(groups.items())
    if len(items) > 8:                                    # los menores se agrupan en "Otros"
        items = items[:7] + [("Otros", sum(v for _, v in items[7:]))]
    colors = [GRAY if k in ("Otros", "Liquidez") else PALETTE[i] for i, (k, _) in enumerate(items)]
    return _fig([go.Pie(labels=[k for k, _ in items], values=[v for _, v in items], hole=0.45, sort=False,
                        marker=dict(colors=colors, line=dict(color="white", width=2)),
                        textinfo="label+percent", textposition="inside", insidetextorientation="horizontal",
                        hovertemplate="%{label}<br>%{value:,.0f}<br>%{percent}<extra></extra>")],
                height=400, uniformtext=dict(minsize=11, mode="hide")).update_layout(
        legend=dict(y=-0.04, yanchor="top"), margin=dict(l=10, r=10, t=10, b=70))


def build(a: dict, bench_name: str, base: str) -> dict:
    out, idx = {}, a["port"].index
    out["equity"] = _fig([_line(idx, (1 + a["port"]).cumprod() * 100, "Cartera", BLUE),
                          _line(idx, (1 + a["bench"]).cumprod() * 100, bench_name, ORANGE, dash="dash")],
                         hovermode="x unified", yaxis_title="Base 100")
    out["drawdown"] = _fig([_line(idx, a["dd_p"], "Cartera", BLUE, fill="tozeroy", fillcolor="rgba(37,125,224,.15)"),
                            _line(idx, a["dd_b"], bench_name, ORANGE, dash="dash")],
                           hovermode="x unified", yaxis_tickformat=".0%")
    out["rolling"] = _fig([_line(a["rolling"].index, a["rolling"], "Sharpe rodante 60d", BLUE),
                           _line(a["rolling"].index, [a["sharpe"]] * len(a["rolling"]), "Sharpe total", GRAY, dash="dot")],
                          hovermode="x unified")
    for key, groups in a["allocation"].items():
        out["alloc_" + key] = _donut(groups)
    perf = sorted(a["perf"], key=lambda r: r["pnl"])
    out["pnl"] = _fig([go.Bar(y=[r["symbol"] for r in perf], x=[r["pnl"] for r in perf], orientation="h",
                              marker_color=[RED if r["pnl"] < 0 else BLUE for r in perf],
                              hovertemplate="%{y}: %{x:+,.0f}<extra></extra>")],
                      height=max(300, 26 * len(perf) + 90), xaxis_title=base, xaxis_tickformat=",.0f")
    m = a["monthly"]
    months = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    years = sorted(set(m.index.year))
    z = [[next((float(v) for d, v in m.items() if d.year == y and d.month == k), None) for k in range(1, 13)]
         for y in years]
    limit = max(float(m.abs().max()), 0.01)
    out["monthly"] = _fig([go.Heatmap(z=z, x=months, y=[str(y) for y in years], zmin=-limit, zmax=limit,
                                      colorscale=[[0, RED], [0.5, "#eeeeec"], [1, BLUE]], texttemplate="%{z:.1%}",
                                      hoverongaps=False, showscale=False)],
                          height=80 + 55 * len(years), yaxis=dict(type="category", autorange="reversed"))
    n = a["names"]
    out["corr"] = _fig([go.Heatmap(z=a["corr"].values, x=n, y=n, zmin=-1, zmax=1, colorscale=DIVERGING,
                                   texttemplate="%{z:.2f}" if len(n) <= 15 else None)],
                       height=max(380, 28 * len(n) + 100), yaxis_autorange="reversed")
    out["risk"] = _fig([go.Bar(x=n, y=[r["weight"] for r in a["breakdown"]], name="Peso", marker_color=BLUE),
                        go.Bar(x=n, y=[r["pcr"] for r in a["breakdown"]], name="Contribución al riesgo",
                               marker_color=ORANGE)], barmode="group", yaxis_tickformat=".0%", bargroupgap=0.05)
    f = a["frontier"]
    if f:
        traces = [go.Scattergl(x=f["vol"], y=f["ret"], mode="markers", name="Carteras aleatorias",
                               marker=dict(size=4, color=f["sharpe"], colorscale=[[0, "#dbe9fa"], [1, "#0d3f7a"]],
                                           colorbar=dict(title="Sharpe")))]
        for key, label, color, symbol in (("current", "Actual", ORANGE, "star"),
                                          ("msr", "Máximo Sharpe", AQUA, "triangle-up"),
                                          ("gmv", "Mínima varianza", RED, "diamond")):
            traces.append(go.Scatter(x=[f[key][0]], y=[f[key][1]], mode="markers", name=label,
                                     marker=dict(size=16, color=color, symbol=symbol,
                                                 line=dict(width=2, color="white"))))
        out["frontier"] = _fig(traces, height=460, xaxis=dict(title="Volatilidad anual", tickformat=".0%"),
                               yaxis=dict(title="Retorno medio anual", tickformat=".0%"))
    d = a["dendro"]
    if d:
        traces = [go.Scatter(x=x, y=y, mode="lines", line=dict(color=BLUE, width=2), hoverinfo="y")
                  for x, y in zip(d["icoord"], d["dcoord"])]
        out["dendro"] = _fig(traces, showlegend=False, yaxis_title="Distancia de correlación",
                             xaxis=dict(tickvals=[5 + 10 * i for i in range(len(n))], ticktext=d["ivl"], range=[0, 10 * len(n)]))
    mc, days = a["mc"], list(range(len(a["mc"]["bands"][50])))
    b = mc["bands"]
    clear = dict(width=0)
    out["mc"] = _fig([
        go.Scatter(x=days, y=b[90], line=clear, showlegend=False, name="P90"),
        go.Scatter(x=days, y=b[10], line=clear, fill="tonexty", fillcolor="rgba(37,125,224,.14)", name="P10–P90"),
        go.Scatter(x=days, y=b[75], line=clear, showlegend=False, name="P75"),
        go.Scatter(x=days, y=b[25], line=clear, fill="tonexty", fillcolor="rgba(37,125,224,.24)", name="P25–P75"),
        _line(days, b[50], "Mediana", BLUE),
        _line(days, [mc["capital"]] * len(days), "Capital actual", GRAY, dash="dash"),
    ], height=420, hovermode="x unified", xaxis_title="Días de negociación", yaxis_title=base,
        yaxis_tickformat=",.0f")
    return {k: v.to_json() for k, v in out.items()}
