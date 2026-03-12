# Polymarket Micro-Bet Trading System

An automated trading bot that identifies and executes micro-bet (long-shot) opportunities on [Polymarket](https://polymarket.com) prediction markets. The system uses LLM-powered AI signals combined with quantitative risk management to place high-payout bets on low-probability events.

## Features

- **AI-Powered Signals** — Claude/GPT + NewsAPI for probability estimation and market mispricing detection
- **Fully Async** — Non-blocking I/O for high-throughput API calls
- **Risk Management** — Circuit breaker, drawdown caps, per-market and daily exposure limits
- **Real-Time Dashboard** — FastAPI monitoring UI with bankroll, positions, and performance metrics
- **Backtesting Engine** — Synthetic market simulator for strategy validation
- **Database Persistence** — Full trade/market/signal audit trail via PostgreSQL
- **Docker-Ready** — Multi-service Docker Compose deployment
- **Dry-Run Default** — No live trading without explicit opt-in

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌──────────────┐
│   Scanner    │────▶│ Market Filter │────▶│  AI Engine   │
│ (Polymarket) │     │ (Long-shots)  │     │ (Claude/GPT) │
└─────────────┘     └──────────────┘     └──────┬───────┘
                                                 │
                    ┌──────────────┐     ┌───────▼───────┐
                    │  Bet Sizer   │◀────│ EV Calculator │
                    │ (Quarter-Kelly)    │ (Edge + Kelly) │
                    └──────┬───────┘     └───────────────┘
                           │
                    ┌──────▼───────┐     ┌──────────────┐
                    │Risk Manager  │────▶│Order Executor │
                    │(Circuit Break)│    │ (CLOB API)    │
                    └──────────────┘     └──────────────┘
```

## Project Structure

```
├── ai_engine/          # LLM-based signal generation (Claude/GPT + news)
├── backtesting/        # Historical simulation engine
├── bot/                # Core orchestrator and market scanner
├── config/             # Environment-driven configuration
├── database/           # SQLAlchemy ORM models and async engine
├── docker/             # Dockerfile and docker-compose.yml
├── execution/          # Polymarket CLOB order placement
├── monitoring/         # FastAPI real-time dashboard (port 8080)
├── scripts/            # DB init and backtest runner
├── strategy/           # Market filter, EV calc, bet sizer, risk manager
├── tests/              # Unit and integration tests
├── main.py             # Entry point
└── requirements.txt    # Python dependencies
```

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 15+
- Redis 7+

### Installation

```bash
# Clone the repository
git clone https://github.com/youshamain-star/Aa.git
cd Aa

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your API keys and database credentials

# Initialize the database
python scripts/init_db.py
```

### Running

```bash
# Dry-run mode (default — no real trades)
python main.py

# With debug logging
python main.py --log-level DEBUG

# Dashboard only
python main.py --dashboard

# Live trading (requires valid Polymarket credentials)
DRY_RUN=false python main.py --live
```

### Docker Deployment

```bash
cd docker
docker-compose up -d

# Services:
#   bot      — Trading bot + dashboard (port 8080)
#   postgres — PostgreSQL database (port 5432)
#   redis    — Redis cache (port 6379)

# View logs
docker-compose logs -f bot
```

## Configuration

All settings are driven by environment variables. See `.env.example` for the full list.

| Variable | Default | Description |
|----------|---------|-------------|
| `DRY_RUN` | `true` | Simulate orders without real execution |
| `SCAN_INTERVAL_SECONDS` | `300` | Market scan interval (5 min) |
| `INITIAL_BANKROLL` | `1000.0` | Starting capital ($) |
| `MAX_PROBABILITY` | `0.02` | Only markets with < 2% probability |
| `MIN_PAYOUT_MULTIPLE` | `50.0` | Minimum 50x payout |
| `MIN_LIQUIDITY_USD` | `500.0` | Minimum order book depth |
| `MAX_DRAWDOWN_PCT` | `0.20` | Circuit breaker at 20% drawdown |
| `AI_PROVIDER` | `anthropic` | LLM provider (`anthropic` or `openai`) |

## Strategy Overview

### Long-Shot Micro-Betting

The bot targets extreme long-shot markets where AI analysis suggests the true probability is higher than what the market prices in:

- **Filter**: Markets with probability < 2% and payout > 50x
- **Signal**: LLM estimates true probability using market context + recent news
- **Sizing**: Quarter-Kelly criterion with $0.25–$1.00 per bet
- **Risk**: Per-market (0.5%), daily (10%), and drawdown (20%) limits

### Expected Value Formula

```
EV = (model_probability × $1.00) - cost_per_share
Edge = model_probability - market_probability
Kelly = (b × p - q) / b  (where b = odds, p = win prob, q = 1-p)
```

## Testing

```bash
# Run all tests
pytest tests/ -v

# Run specific module
pytest tests/test_ev_calculator.py -v
pytest tests/test_risk_manager.py -v
```

## Monitoring

The dashboard is available at `http://localhost:8080` when the bot is running.

**API Endpoints:**
- `GET /api/status` — Bankroll, risk state, uptime
- `GET /api/positions` — Open market exposures
- `GET /api/trades` — Trade history (paginated)
- `GET /api/performance` — Sharpe ratio, drawdown, ROI
- `GET /api/health` — Health check

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Runtime | Python 3.11, asyncio |
| HTTP | httpx (async) |
| Blockchain | web3 (Polygon) |
| AI | Anthropic (Claude), OpenAI (GPT) |
| Database | PostgreSQL, SQLAlchemy 2.0, asyncpg |
| Cache | Redis |
| Web | FastAPI, Uvicorn |
| Data | NumPy, Pandas, scikit-learn |
| Deploy | Docker, Docker Compose |
| Tests | pytest, pytest-asyncio |

## Documentation

- [Architecture Guide](ARCHITECTURE.md) — System design and component details
- [Deployment Guide](DEPLOYMENT.md) — Production deployment instructions
- [Wiki](WIKI.md) — In-depth technical reference

## Security

- Never commit `.env` files — all secrets via environment variables
- API keys should be stored in AWS Secrets Manager or similar in production
- HMAC-SHA256 authentication for Polymarket CLOB API
- Non-root Docker user (`botuser`)
- Dry-run enabled by default — explicit opt-in for live trading

## License

This project is for educational and research purposes. Use at your own risk. Trading on prediction markets involves financial risk.
