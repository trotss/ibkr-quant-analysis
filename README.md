# Cartera Quant

A local web application for quantitative analysis of a stock and ETF portfolio. It reads your positions from Interactive Brokers, or takes a list of tickers and weights that you type, and turns them into a dashboard of allocation, performance, risk, optimisation and simulation.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)
![Flask](https://img.shields.io/badge/Web-Flask-000000)
![Charts](https://img.shields.io/badge/Charts-Plotly-3F4F75)
![IBKR](https://img.shields.io/badge/IBKR-read--only-D81222)

![Overview of the dashboard in manual mode](docs/img/overview.png)

> All screenshots in this document use fictitious tickers and simulated prices. The interface itself is in Spanish.

## Contents

- [What it does](#what-it-does)
- [Quick start](#quick-start)
- [The two modes](#the-two-modes)
- [Dashboard tour](#dashboard-tour)
- [Architecture](#architecture)
- [Methodology](#methodology)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)

## What it does

The application answers five questions about a portfolio:

| Question | What you get |
|---|---|
| Where is my money? | Donut charts by position, sector, currency and asset type, plus concentration figures |
| How has it behaved? | Equity curve against a benchmark, drawdown, monthly returns, per-position performance |
| How much can I lose? | Value at Risk, expected shortfall, stress days, market scenarios |
| Where does the risk come from? | Correlations, risk contribution per asset, hierarchical clustering |
| What could I change? | Efficient frontier, maximum Sharpe, minimum variance and risk parity weights |

It never places orders. The Interactive Brokers connection is opened in read-only mode, and the web server only listens on your own machine (`127.0.0.1`).

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000>, choose a mode and press **Calcular** (Calculate). Nothing is fetched until you do.

## The two modes

| | Interactive Brokers | Manual portfolio |
|---|---|---|
| Positions | Read from your account | Typed as ticker and percentage |
| Price history | IBKR (optional Yahoo Finance fallback for USD) | Yahoo Finance |
| Requires TWS or IB Gateway | Yes, running and logged in | No |
| Weights | Invested positions, or net liquidation value | Percentage of the capital you enter |
| Unallocated money | Account cash | Cash with zero return |
| Short positions | Supported | Not supported |
| Unrealised P&L and margin | Yes | No |

### Interactive Brokers mode

In TWS or IB Gateway, open **API > Settings** in the global configuration and:

1. Enable **ActiveX and Socket Clients** (IB Gateway has it always enabled).
2. Keep **Read-Only API** checked.
3. Check the socket port. The application uses `7496` by default.

| Program | Live | Paper |
|---|---|---|
| TWS | 7496 | 7497 |
| IB Gateway | 4001 | 4002 |

Set your account in `IB_ACCOUNT` (see [Configuration](#configuration)). The currency-ledger option that adds the `$LEDGER-` prefix to account values must be unchecked, otherwise exchange rates are not found.

### Manual mode

Write one position per line, using Yahoo Finance symbols:

```text
NFLX 30
ORCL: 25%
SAN.MC;20,5
VOD.L 10
```

- Markets outside the United States need a suffix (`.MC` for Madrid, `.L` for London).
- The total cannot exceed 100%. Anything missing is held as cash.
- Choose the capital and its currency: EUR, USD, GBP or CHF.
- The result URL contains the portfolio, so a bookmark saves it.

## Dashboard tour

### Allocation

![Allocation donut charts](docs/img/allocation.png)

Exposure is measured in absolute value. Positive cash appears as its own slice, and small positions are grouped as "Otros" (Others) when there are more than eight.

### Performance and risk

![Drawdown, rolling Sharpe, correlations and risk contribution](docs/img/risk.png)

Comparing each asset's weight with its share of total risk shows which positions drive volatility.

### Optimisation

![Efficient frontier](docs/img/frontier.png)

5,000 random long-only portfolios are drawn and compared with the current one. This section ignores cash: every portfolio, including yours, is measured as 100% invested. The optimal weights come from a numerical optimiser, and the dashboard shows the amounts to buy or sell to reach each target.

### Monte Carlo

![One-year Monte Carlo simulation](docs/img/montecarlo.png)

10,000 one-year paths drawn from a Student t distribution fitted to the portfolio's daily log returns. The drift can be kept at its historical value or set to zero to isolate risk.

### All sections

| Section | Content |
|---|---|
| Summary tiles | Value, cash, VaR and tail loss in money; P&L, buying power and margin in IBKR mode |
| Allocation | Four donut charts and concentration (largest, top three, effective number, HHI) |
| Performance | 1 month, 3 months, year to date, 1 year, distance from 52-week high, volatility, beta |
| Scorecard | Portfolio against benchmark, with a qualitative status per metric |
| Charts | Equity curve, drawdown, 60-day rolling Sharpe, monthly return heatmap |
| Risk | Correlation matrix, marginal and percentage risk contribution, VaR contribution |
| CAPM and stress | Alpha, beta, R squared, p-value; the five worst benchmark days |
| Optimisation | Efficient frontier, three target portfolios, rebalancing amounts |
| Scenarios | Estimated impact of a benchmark move of -5%, -10%, -20% and +10% |
| Export | Positions of the last portfolio shown, as CSV |

## Architecture

```mermaid
flowchart LR
    U([Browser]) -->|mode and parameters| A[app.py<br/>Flask routes and cache]
    A -->|IBKR mode| I[ibkr.py]
    A -->|manual mode| M[manual.py]
    I -->|read-only API| T[(TWS or<br/>IB Gateway)]
    I -.->|optional fallback| Y[(Yahoo Finance)]
    M --> Y
    I --> S{{Snapshot}}
    M --> S
    S --> Q[quant.py<br/>analytics]
    Q --> C[charts.py<br/>Plotly figures]
    C --> H[templates/index.html]
    H --> U
```

Both data sources return the same structure, the **snapshot** (positions, holdings, account summary and daily prices in the base currency). The analytics therefore do not depend on where the data came from.

### Request lifecycle

```mermaid
sequenceDiagram
    participant B as Browser
    participant F as Flask
    participant D as Data source
    participant Q as Analytics
    B->>F: GET / with mode and parameters
    alt not cached, or refresh requested
        F->>D: fetch positions, prices and FX
        D-->>F: snapshot
    else cached
        F->>F: reuse snapshot
    end
    F->>Q: analyse(snapshot)
    Q-->>F: metrics
    F-->>B: HTML with interactive charts
```

The cache lives in memory and is cleared when the server stops. **Actualizar datos** (Refresh data) forces a new download.

### Data preparation

```mermaid
flowchart LR
    P[Adjusted daily prices] --> D[Drop today's<br/>incomplete bar]
    D --> F[Fill market holidays<br/>up to 5 days]
    F --> X[Convert to<br/>base currency]
    X --> W[Keep common<br/>date window]
    W --> R[Daily returns]
```

Because prices are converted before returns are computed, **currency risk is part of every figure**. The common window starts when the youngest asset starts, and the dashboard warns you when that shortens it. At least 61 common days are required.

## Methodology

The current weights are held constant over the whole period: $r_{p,t} = \sum_i w_i \, r_{i,t}$. A year is 252 trading days and $r_f$ is the annual risk-free rate (4% by default).

| Metric | Definition |
|---|---|
| CAGR | $\prod_t (1+r_t)^{252/N} - 1$ |
| Volatility | Daily standard deviation times $\sqrt{252}$ |
| Sharpe | $(\text{CAGR} - r_f) / \sigma$ |
| Sortino | $(\text{CAGR} - r_f) / \sigma_{down}$, downside deviation over all days |
| Calmar | CAGR divided by the absolute maximum drawdown |
| Beta and alpha | Single-factor CAPM regression on excess returns |
| VaR 95% | Historical 5th percentile of daily returns |
| CVaR 95% | Mean of the returns at or below the VaR |
| Tail ratio | 95th percentile divided by the absolute 5th percentile |
| Diversification ratio | $\sum_i \lvert w_i \rvert \sigma_i / \sigma_p$ |
| Risk contribution | $w_i (\Sigma w)_i / \sigma_p^2$, adding up to 100% |
| HHI | Sum of squared exposure shares; its inverse is the effective number of positions |

| Model | Approach |
|---|---|
| Maximum Sharpe and minimum variance | SLSQP optimiser, long only, weights adding to 100% |
| Risk parity | Weights that equalise each asset's risk contribution |
| Clustering | Ward linkage on the distance $\sqrt{0.5(1-\rho)}$ |
| Scenarios | Linear: position value times one-year beta times market move |
| Monte Carlo | Student t on log returns; daily draws are capped at 0.7 in absolute value |

## Configuration

Defaults live in `config.py`. Each of these can be overridden with an environment variable.

| Variable | Default | Purpose |
|---|---|---|
| `IB_HOST` | `127.0.0.1` | TWS or Gateway host |
| `IB_PORT` | `7496` | Socket port |
| `IB_CLIENT_ID` | `17` | API client identifier |
| `IB_ACCOUNT` | set in `config.py` | Account to read |
| `BENCHMARK` | `SPY` | Comparison ticker |
| `START_DATE` | `2024-03-25` | Start of the history |
| `RISK_FREE_RATE` | `0.04` | Annual rate, as a fraction |
| `YF_FALLBACK` | `0` | `1` fills missing USD history from Yahoo Finance |
| `WEB_PORT` | `5000` | Local web port |

```bash
IB_PORT=4001 IB_ACCOUNT=U1234567 python app.py            # macOS and Linux
```

```powershell
$env:IB_PORT="4001"; $env:IB_ACCOUNT="U1234567"; python app.py
```

## Project structure

```text
.
|-- app.py              Flask server: routes, input validation, cache, CSV export
|-- config.py           Settings and environment variables
|-- ibkr.py             Positions, account data, history and FX from the TWS API
|-- manual.py           Parsing of typed portfolios and Yahoo Finance download
|-- quant.py            Metrics, optimisation, clustering and Monte Carlo
|-- charts.py           Plotly figures
|-- templates/
|   `-- index.html      Single-page dashboard
|-- docs/img/           Screenshots used in this document
`-- requirements.txt    Dependencies
```

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Cannot connect to TWS or Gateway | Program closed, API disabled, or wrong `IB_PORT` |
| Missing exchange rate | Uncheck the `$LEDGER-` prefix option in the API settings |
| A position shows as without history | No market data subscription; try `YF_FALLBACK=1` for USD stocks |
| Client ID already in use | Change `IB_CLIENT_ID` |
| Several accounts detected | Set `IB_ACCOUNT` |
| Port 5000 busy (common on macOS) | Set `WEB_PORT=5050` |
| Yahoo returns no data | Check the symbol, its market suffix and the start date |

## Limitations

- The results are a historical simulation of current weights, **not the actual performance of your account**.
- Only stocks and ETFs enter the risk analysis. In IBKR mode, options, futures and other instruments are listed separately and appear in the allocation charts.
- Constant weights imply daily rebalancing. Commissions, taxes and financing costs are ignored.
- Optimal weights are computed on the same period they are judged on, so they depend heavily on the sample.
- Yahoo Finance is an unofficial data source and may be incomplete or unavailable.

This tool is for information only and is not financial advice.
