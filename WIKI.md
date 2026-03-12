# Polymarket Micro-Bet Trading System — Wiki

## Table of Contents

1. [System Overview](#system-overview)
2. [Core Components](#core-components)
3. [Trading Logic](#trading-logic)
4. [AI Signal Generation](#ai-signal-generation)
5. [Risk Management](#risk-management)
6. [Database Schema](#database-schema)
7. [Polymarket API Integration](#polymarket-api-integration)
8. [Backtesting](#backtesting)
9. [Monitoring Dashboard](#monitoring-dashboard)
10. [Deployment](#deployment)
11. [Troubleshooting](#troubleshooting)

---

## System Overview

The Polymarket Micro-Bet Trading System is an automated bot that scans prediction markets for long-shot opportunities, uses AI to estimate true probabilities, and places small bets where it detects mispricing. The system runs on a 5-minute cycle and is designed for 24/7 unattended operation.

### Design Principles

- **Safety First**: Dry-run by default, circuit breakers, exposure limits
- **Async Throughout**: All I/O operations are non-blocking
- **Modular Architecture**: Each component is independently testable
- **Environment-Driven Config**: Zero hardcoded secrets or parameters

### Execution Cycle

Each 5-minute cycle follows this flow:

```
1. Risk Check     → Is the circuit breaker off? Is drawdown acceptable?
2. Scan Markets   → Fetch ~500 active markets from Polymarket
3. Filter         → Screen for: prob < 2%, payout > 50x, liquidity > $500
4. AI Signals     → LLM probability estimates for top 20 candidates (batch of 10)
5. EV Calculation → Expected value and Kelly fraction for each opportunity
6. Bet Sizing     → Quarter-Kelly with min/max clamps and exposure checks
7. Execution      → Place limit orders via CLOB API (or simulate in dry-run)
8. Persistence    → Save trades, signals, and market data to PostgreSQL
9. Sleep          → Wait 5 minutes, repeat
```

---

## Core Components

### Bot Orchestrator (`bot/orchestrator.py`)

The main event loop that coordinates all subsystems. Key responsibilities:

- Initializes all components (scanner, filter, AI engine, calculator, sizer, risk manager, executor)
- Runs the trading cycle on a configurable interval
- Handles graceful shutdown on SIGINT/SIGTERM
- Logs cycle results and errors

### Market Scanner (`bot/scanner.py`)

Fetches live market data from Polymarket's APIs:

- **Gamma API** (`gamma-api.polymarket.com`): Market metadata, questions, categories, expiry dates
- **CLOB API** (`clob.polymarket.com`): Order books, current prices, token IDs

The scanner paginates through up to 500 active markets per cycle and normalizes the data into `MarketData` dataclass objects.

### Market Filter (`strategy/market_filter.py`)

Screens markets for long-shot micro-bet opportunities:

```python
# A market passes the filter if:
probability < 0.02          # Only extreme long-shots (< 2%)
payout_multiple > 50.0      # At least 50x return
liquidity > 500.0           # Enough depth for execution
is_active == True           # Market is still open
```

Each market's YES and NO outcomes are evaluated separately, producing `FilterResult` objects.

### EV Calculator (`strategy/ev_calculator.py`)

Computes expected value and optimal bet fraction:

**Expected Value:**
```
cost_per_share = market_probability
payout_per_share = $1.00
EV = (model_probability × payout) - cost_per_share
```

**Kelly Criterion:**
```
b = (payout / cost) - 1    # Net odds
p = model_probability       # Win probability
q = 1 - p                   # Loss probability
f* = (b × p - q) / b       # Optimal fraction of bankroll
```

Only opportunities with positive EV (`EV > 0`) and positive Kelly fraction are passed forward.

### Bet Sizer (`strategy/bet_sizer.py`)

Determines position size using conservative Quarter-Kelly:

```
kelly_size = kelly_fraction × 0.25 × current_bankroll
final_size = clamp(kelly_size, min=$0.25, max=$1.00)
```

Additional constraints:
- Per-market exposure cannot exceed 0.5% of bankroll
- Daily total exposure cannot exceed 10% of bankroll
- Minimum viable bet is $0.25

### Order Executor (`execution/order_executor.py`)

Places orders on Polymarket's Central Limit Order Book (CLOB):

- **Dry-Run Mode**: Simulates order fills, returns mock responses
- **Live Mode**: Builds order payload, signs with HMAC-SHA256, POSTs to CLOB API

Order payload includes: token ID, side (BUY), price, size, and expiration.

---

## Trading Logic

### Why Long-Shots?

Prediction markets systematically misprice extreme events because:

1. **Liquidity bias**: Market makers focus on high-probability outcomes
2. **Attention asymmetry**: Traders overlook low-probability events
3. **News lag**: Breaking developments take time to be priced in
4. **Psychological anchoring**: Traders anchor to current prices

### Edge Detection

The bot's edge comes from AI analysis that incorporates:

1. **Recent news** that the market hasn't fully priced in
2. **Cross-market context** from related prediction markets
3. **Historical patterns** in similar event categories
4. **Probability calibration** — LLMs can estimate probabilities that differ from market consensus

### Position Management

- All positions are BUY-side only (buying underpriced outcomes)
- No hedging or shorting in current implementation
- Positions resolve automatically when markets close
- Winning shares pay $1.00; losing shares pay $0.00

---

## AI Signal Generation

### Architecture (`ai_engine/signal_generator.py`)

The AI engine generates probability estimates through a multi-step process:

1. **News Retrieval**: Fetch recent articles via NewsAPI for the market's topic
2. **Prompt Construction**: Build a structured prompt with market data + news context
3. **LLM Inference**: Call Claude or GPT with the analysis prompt
4. **Response Parsing**: Extract structured JSON with probability, confidence, and reasoning

### Prompt Template

```
You are a prediction market analyst. Evaluate this market:
- Question: {question}
- Description: {description}
- Category: {category}
- Current probability: {probability}
- Expiry: {end_date}
- Liquidity: ${liquidity}

Recent news:
{news_articles}

Estimate the TRUE probability (not the market probability).
Focus on information that suggests mispricing.

Respond with JSON only:
{
  "model_probability": 0.XX,
  "confidence": "low|medium|high",
  "reasoning": "..."
}
```

### LLM Providers

| Provider | Model | Use Case |
|----------|-------|----------|
| Anthropic | claude-sonnet-4-20250514 | Primary (default) |
| OpenAI | gpt-4o | Fallback |

### Batch Processing

Signals are generated in batches of up to 10 markets per cycle to balance API costs against coverage. Markets are prioritized by liquidity and payout multiple.

---

## Risk Management

### Risk Manager (`strategy/risk_manager.py`)

The risk manager maintains a real-time view of portfolio risk and enforces hard limits.

### Risk State

```python
@dataclass
class RiskState:
    current_bankroll: float     # Current available capital
    initial_bankroll: float     # Starting capital
    peak_bankroll: float        # Highest watermark
    drawdown_pct: float         # Current drawdown from peak
    daily_exposure: float       # Total $ exposed today
    daily_trades: int           # Number of trades today
    market_exposures: dict      # Per-market $ exposure
    circuit_breaker: bool       # Emergency stop flag
```

### Risk Controls

| Control | Threshold | Action |
|---------|-----------|--------|
| Max Drawdown | 20% from peak | Trigger circuit breaker |
| Max Loss | 20% from initial | Trigger circuit breaker |
| Daily Exposure | 10% of bankroll | Reject new trades |
| Per-Market Exposure | 0.5% of bankroll | Reject trade for that market |
| Circuit Breaker | Triggered | Halt all trading |

### Circuit Breaker

When triggered, the circuit breaker:
- Immediately stops all new order placement
- Logs the trigger event with full risk state
- Requires manual reset to resume trading
- Can be reset via the monitoring dashboard or environment restart

---

## Database Schema

### Markets Table

```sql
CREATE TABLE markets (
    id              SERIAL PRIMARY KEY,
    condition_id    VARCHAR UNIQUE NOT NULL,
    question        TEXT,
    description     TEXT,
    category        VARCHAR,
    tokens          JSON,            -- YES/NO token IDs
    probability_yes FLOAT,
    probability_no  FLOAT,
    liquidity       FLOAT,
    volume          FLOAT,
    end_date        TIMESTAMP,
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);
-- Indexes: condition_id, (is_active, probability_yes), category
```

### Trades Table

```sql
CREATE TABLE trades (
    id              SERIAL PRIMARY KEY,
    market_id       INTEGER REFERENCES markets(id),
    condition_id    VARCHAR NOT NULL,
    direction       VARCHAR NOT NULL,    -- 'YES' or 'NO'
    price           FLOAT NOT NULL,      -- Cost per share
    size            FLOAT NOT NULL,      -- Number of shares
    cost            FLOAT NOT NULL,      -- Total cost
    potential_payout FLOAT,              -- If wins
    expected_value  FLOAT,
    kelly_fraction  FLOAT,
    model_probability FLOAT,
    confidence      VARCHAR,
    order_id        VARCHAR,
    status          VARCHAR DEFAULT 'pending',
    created_at      TIMESTAMP DEFAULT NOW()
);
```

### Signals Table

```sql
CREATE TABLE signals (
    id                SERIAL PRIMARY KEY,
    market_id         INTEGER REFERENCES markets(id),
    condition_id      VARCHAR NOT NULL,
    model_probability FLOAT NOT NULL,
    market_probability FLOAT,
    confidence        VARCHAR,
    reasoning         TEXT,
    news_context      TEXT,
    created_at        TIMESTAMP DEFAULT NOW()
);
```

---

## Polymarket API Integration

### Gamma API (Market Data)

- **Base URL**: `https://gamma-api.polymarket.com`
- **Auth**: None required
- **Rate Limit**: ~100 req/min

Key endpoints:
```
GET /markets?active=true&limit=100&offset=0
GET /markets/{condition_id}
```

### CLOB API (Trading)

- **Base URL**: `https://clob.polymarket.com`
- **Auth**: API Key + HMAC-SHA256 signature
- **Rate Limit**: ~10 req/sec

Key endpoints:
```
POST /order          # Place a new order
DELETE /order/{id}   # Cancel an order
GET /orders          # List open orders
GET /book?token_id=  # Order book for a token
GET /price?token_id= # Current price
```

### Authentication

CLOB API requests are authenticated with:
1. `POLY_API_KEY` header
2. `POLY_TIMESTAMP` header (Unix timestamp)
3. `POLY_SIGNATURE` header (HMAC-SHA256 of request body + timestamp)
4. `POLY_PASSPHRASE` header

---

## Backtesting

### Simulator (`backtesting/simulator.py`)

The backtesting engine generates synthetic markets and simulates trading:

**Market Generation:**
```python
market_probability ~ Beta(0.5, 30)           # Skewed to low probabilities
true_probability = market_prob × (1 + N(0, 0.3))  # Realistic mispricing
liquidity ~ LogNormal(7, 1.5)                # Range: $100–$50k
```

**Simulation Modes:**

1. **Without AI** — Uses market probability with a fixed 1.5x edge assumption
2. **With AI** — Simulates AI signal generation with configurable accuracy (default: 60%)

### Backtest Metrics

| Metric | Description |
|--------|-------------|
| Win Rate | Percentage of trades that resolved profitably |
| Profit Factor | Gross profits / gross losses |
| Sharpe Ratio | Risk-adjusted return (annualized) |
| Max Drawdown | Largest peak-to-trough decline |
| ROI | Total return on initial bankroll |

### Running a Backtest

```bash
# Default: 1000 simulated markets, 90-day window
python scripts/run_backtest.py

# Custom parameters
python scripts/run_backtest.py --markets 5000 --days 180
```

---

## Monitoring Dashboard

### FastAPI Application (`monitoring/dashboard.py`)

The monitoring dashboard runs on port 8080 and provides real-time visibility into bot operation.

### Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | HTML dashboard with live stats |
| `/api/status` | GET | Bankroll, risk state, uptime, config |
| `/api/positions` | GET | Open market exposures |
| `/api/trades` | GET | Trade history (paginated) |
| `/api/performance` | GET | Sharpe, drawdown, ROI |
| `/api/health` | GET | Health check (Docker readiness) |

### Dashboard Metrics

- Current bankroll and ROI percentage
- Drawdown from peak
- Daily exposure and trade count
- Circuit breaker status
- List of open positions with market details
- Recent trade history

---

## Deployment

### Local Development

```bash
pip install -r requirements.txt
cp .env.example .env
python scripts/init_db.py
python main.py
```

### Docker Compose

```bash
cd docker
docker-compose up -d
```

**Services:**
- `bot` (port 8080): Trading bot + FastAPI dashboard
- `postgres` (port 5432): PostgreSQL database
- `redis` (port 6379): Redis cache

### Production (AWS)

**EC2:**
```bash
# t3.small instance, Ubuntu 22.04
sudo apt update && sudo apt install docker.io docker-compose
# Clone repo, configure .env, docker-compose up -d
```

**ECS Fargate:**
1. Push Docker image to ECR
2. Create ECS task definition
3. Provision RDS PostgreSQL + ElastiCache Redis
4. Store secrets in AWS Secrets Manager
5. Launch ECS service with auto-scaling

See [DEPLOYMENT.md](DEPLOYMENT.md) for detailed production instructions.

---

## Troubleshooting

### Common Issues

**Bot starts but places no trades:**
- Check `DRY_RUN` is set correctly
- Verify Polymarket API credentials are valid
- Ensure markets pass the filter (prob < 2%, payout > 50x)
- Check AI provider API key is set

**Circuit breaker triggered:**
- Review logs for drawdown events
- Check `/api/status` for current risk state
- Restart the bot to reset the circuit breaker

**Database connection errors:**
- Verify PostgreSQL is running and accessible
- Check `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD` in `.env`
- Run `python scripts/init_db.py` to create tables

**AI signals returning errors:**
- Verify `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` is set
- Check API rate limits and billing status
- Review logs for LLM response parsing errors

**Docker issues:**
- Run `docker-compose logs -f bot` for bot logs
- Check `docker-compose ps` for service status
- Ensure ports 8080, 5432, 6379 are not in use

### Logs

Logs are written to both stdout and file:
- **Console**: Configurable via `LOG_LEVEL` (default: INFO)
- **File**: `logs/bot.log` (when running locally)
- **Docker**: `docker-compose logs -f bot`

### Health Check

```bash
curl http://localhost:8080/api/health
# Expected: {"status": "healthy", "uptime": "..."}
```
