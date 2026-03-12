# Deployment Guide

## Local Deployment

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Copy and configure environment
cp .env.example .env
# Edit .env with your API keys

# 3. Run backtest (no external dependencies needed)
python scripts/run_backtest.py

# 4. Run tests
python -m pytest tests/ -v

# 5. Start bot (dry-run mode by default)
python main.py

# 6. Start bot in live mode (REAL MONEY)
python main.py --live

# 7. Dashboard only
python main.py --dashboard
```

## Docker Deployment

```bash
# 1. Configure environment
cp .env.example .env
# Edit .env with your values

# 2. Build and start all services
cd docker
docker-compose up -d

# 3. View logs
docker-compose logs -f bot

# 4. Stop
docker-compose down
```

Services started:
- **bot**: Trading bot + dashboard on port 8080
- **postgres**: PostgreSQL on port 5432
- **redis**: Redis on port 6379

## Cloud Deployment (AWS)

### Option A: EC2

```bash
# 1. Launch t3.small EC2 instance (Ubuntu 22.04)
# 2. SSH in and install Docker
sudo apt update && sudo apt install -y docker.io docker-compose
sudo usermod -aG docker $USER

# 3. Clone repo and deploy
git clone <your-repo> && cd ss
cp .env.example .env
# Edit .env

cd docker && docker-compose up -d
```

### Option B: ECS Fargate

1. Push image to ECR
2. Create ECS task definition using `docker/Dockerfile`
3. Create RDS PostgreSQL and ElastiCache Redis
4. Set environment variables from Secrets Manager
5. Create ECS service with desired count = 1

### Monitoring

- Dashboard: `http://<host>:8080`
- Health check: `http://<host>:8080/api/health`
- Logs: `trading_bot.log` or `docker-compose logs`

---

## Safety and Compliance

### Legal Considerations
- Polymarket operates on Polygon (L2). Regulatory status varies by jurisdiction.
- US users face restrictions on certain markets. Verify local laws before trading.
- This system is for educational and research purposes. Use at your own risk.

### API Rate Limits
- Polymarket CLOB API: ~10 requests/second
- Gamma API: ~5 requests/second
- The scanner batches requests and respects rate limits via httpx timeouts
- The 5-minute scan interval keeps well within limits

### Security Practices
- **Never commit `.env` or private keys** — `.env` is in `.gitignore`
- Store `POLYMARKET_PRIVATE_KEY` in a secrets manager (AWS Secrets Manager, Vault)
- The bot runs as non-root in Docker
- All API calls use HMAC-signed authentication
- `DRY_RUN=true` by default — must explicitly enable live trading
- Circuit breaker halts all trading at 20% drawdown
