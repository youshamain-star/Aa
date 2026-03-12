# Polymarket Micro-Bet Trading System Architecture

## System Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                         ORCHESTRATOR (bot/orchestrator.py)          │
│                    Main loop: scan → filter → signal → trade        │
│                         Runs every 5 minutes                        │
└───────┬──────────┬──────────┬──────────┬──────────┬────────────────┘
        │          │          │          │          │
        ▼          ▼          ▼          ▼          ▼
┌───────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌──────────────┐
│  SCANNER  │ │ FILTER  │ │   AI    │ │   EV    │ │  EXECUTOR    │
│           │ │         │ │ ENGINE  │ │  CALC   │ │              │
│ Polymarket│ │ prob<2% │ │ Claude/ │ │ EV>0    │ │ CLOB orders  │
│ Gamma API │ │ 50x+    │ │ GPT     │ │ Kelly   │ │ dry-run mode │
│ CLOB API  │ │ liq>$500│ │ NewsAPI │ │ sizing  │ │              │
└───────────┘ └─────────┘ └─────────┘ └─────────┘ └──────────────┘
                                           │
        ┌──────────────────────────────────┘
        ▼
┌───────────────┐  ┌──────────────┐  ┌──────────────────────┐
│ RISK MANAGER  │  │  DATABASE    │  │  MONITORING          │
│               │  │              │  │  DASHBOARD           │
│ Drawdown cap  │  │ PostgreSQL   │  │                      │
│ Daily limits  │  │ markets      │  │ FastAPI + HTML/JS    │
│ Per-market    │  │ trades       │  │ http://localhost:8080 │
│ Circuit break │  │ positions    │  │                      │
│               │  │ signals      │  │ /api/status           │
│               │  │ metrics      │  │ /api/positions        │
└───────────────┘  └──────────────┘  └──────────────────────┘
```

## Data Flow

```
1. SCAN      → Polymarket API → 500 active markets
2. FILTER    → probability < 2%, payout > 50x, liquidity > $500
3. SIGNAL    → LLM analyzes market + news → model probability
4. EV CALC   → EV = (model_prob × $1) - cost_per_share
5. BET SIZE  → Quarter-Kelly, capped $0.25-$1.00
6. RISK      → Check drawdown, daily exposure, per-market limits
7. EXECUTE   → Place limit order on CLOB (or dry-run simulate)
8. LOG       → Trade → PostgreSQL, update risk state
9. REPEAT    → Every 5 minutes
```

## Strategy: Long-Shot Micro-Bets

| Parameter              | Value    |
|------------------------|----------|
| Initial bankroll       | $1,000   |
| Bet size range         | $0.25-$1 |
| Max probability        | 2%       |
| Min payout multiple    | 50x      |
| Min liquidity          | $500     |
| Max exposure/market    | 0.5%     |
| Max daily exposure     | 10%      |
| Circuit breaker        | 20% loss |

**EV Formula:** `EV = (model_probability × payout) - cost`
**Kelly Sizing:** `f* = (bp - q) / b` where b = payout odds, p = win prob

## Project Structure

```
ss/
├── main.py                    # Entry point
├── config/
│   └── settings.py            # All configuration
├── bot/
│   ├── scanner.py             # Polymarket data ingestion
│   └── orchestrator.py        # Main trading loop
├── strategy/
│   ├── ev_calculator.py       # Expected value math
│   ├── bet_sizer.py           # Kelly-based bet sizing
│   ├── market_filter.py       # Long-shot screening
│   └── risk_manager.py        # Risk controls & circuit breaker
├── ai_engine/
│   └── signal_generator.py    # LLM probability estimation
├── execution/
│   └── order_executor.py      # CLOB order placement
├── database/
│   ├── models.py              # SQLAlchemy ORM models
│   └── engine.py              # DB session management
├── backtesting/
│   └── simulator.py           # Historical simulation engine
├── monitoring/
│   └── dashboard.py           # FastAPI monitoring UI
├── tests/
│   ├── test_ev_calculator.py
│   ├── test_bet_sizer.py
│   ├── test_risk_manager.py
│   ├── test_market_filter.py
│   ├── test_backtest.py
│   └── test_e2e.py
├── docker/
│   ├── Dockerfile
│   └── docker-compose.yml
├── scripts/
│   ├── run_backtest.py
│   └── init_db.py
└── requirements.txt
```
