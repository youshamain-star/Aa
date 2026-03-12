"""
FastAPI monitoring dashboard.

Provides REST endpoints for:
- Portfolio status
- Trade history
- Performance metrics
- Risk state
- System health
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse

from config.settings import get_config
from strategy.risk_manager import RiskManager

logger = logging.getLogger(__name__)

app = FastAPI(title="Polymarket Trading Bot Dashboard", version="1.0.0")

# Global reference to the bot's risk manager (set by main.py)
_risk_manager: Optional[RiskManager] = None
_bot_start_time: Optional[datetime] = None


def set_risk_manager(rm: RiskManager):
    global _risk_manager
    _risk_manager = rm


def set_start_time(t: datetime):
    global _bot_start_time
    _bot_start_time = t


@app.get("/")
async def index():
    return HTMLResponse(DASHBOARD_HTML)


@app.get("/api/status")
async def get_status():
    """Get current bot status and portfolio summary."""
    if _risk_manager is None:
        return {"status": "not_initialized"}

    state = _risk_manager.state
    return {
        "status": "running" if not state.circuit_breaker_active else "circuit_breaker",
        "uptime_seconds": (datetime.now(timezone.utc) - _bot_start_time).total_seconds() if _bot_start_time else 0,
        "bankroll": {
            "current": float(state.current_bankroll),
            "initial": float(state.initial_bankroll),
            "peak": float(state.peak_bankroll),
            "total_pnl": float(state.total_pnl),
            "roi_pct": float(state.roi_pct),
        },
        "risk": {
            "drawdown_pct": float(state.drawdown_pct) * 100,
            "daily_exposure": float(state.daily_exposure),
            "daily_trades": state.daily_trades,
            "total_invested": float(state.total_invested),
            "open_markets": len(state.market_exposures),
            "circuit_breaker_active": state.circuit_breaker_active,
            "circuit_breaker_reason": state.circuit_breaker_reason,
        },
        "config": {
            "dry_run": get_config().bot.dry_run,
            "environment": get_config().bot.environment.value,
            "scan_interval": get_config().bot.scan_interval_seconds,
        },
    }


@app.get("/api/positions")
async def get_positions():
    """Get current open positions."""
    if _risk_manager is None:
        return {"positions": []}

    positions = [
        {"condition_id": cid, "exposure": exp}
        for cid, exp in _risk_manager.state.market_exposures.items()
    ]
    return {"positions": positions, "count": len(positions)}


@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Polymarket Trading Bot</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: 'Segoe UI', system-ui, sans-serif; background: #0f1117; color: #e0e0e0; }
  .header { background: #1a1d27; padding: 20px 30px; border-bottom: 1px solid #2a2d3a; }
  .header h1 { font-size: 1.4rem; color: #4fc3f7; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; padding: 20px 30px; }
  .card { background: #1a1d27; border-radius: 12px; padding: 20px; border: 1px solid #2a2d3a; }
  .card h3 { color: #888; font-size: 0.85rem; text-transform: uppercase; margin-bottom: 12px; }
  .metric { font-size: 2rem; font-weight: 700; }
  .positive { color: #4caf50; }
  .negative { color: #f44336; }
  .neutral { color: #4fc3f7; }
  .sub { font-size: 0.85rem; color: #666; margin-top: 4px; }
  #status-dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 8px; }
  .running { background: #4caf50; }
  .stopped { background: #f44336; }
</style>
</head>
<body>
<div class="header">
  <h1><span id="status-dot" class="stopped"></span>Polymarket Micro-Bet Bot</h1>
</div>
<div class="grid">
  <div class="card">
    <h3>Bankroll</h3>
    <div id="bankroll" class="metric neutral">$--</div>
    <div id="bankroll-pnl" class="sub">PnL: --</div>
  </div>
  <div class="card">
    <h3>ROI</h3>
    <div id="roi" class="metric neutral">--%</div>
    <div id="peak" class="sub">Peak: --</div>
  </div>
  <div class="card">
    <h3>Daily Exposure</h3>
    <div id="daily-exp" class="metric neutral">$--</div>
    <div id="daily-trades" class="sub">Trades today: --</div>
  </div>
  <div class="card">
    <h3>Risk</h3>
    <div id="drawdown" class="metric neutral">--%</div>
    <div id="circuit" class="sub">Circuit breaker: --</div>
  </div>
  <div class="card">
    <h3>Open Positions</h3>
    <div id="positions" class="metric neutral">--</div>
    <div id="invested" class="sub">Total invested: --</div>
  </div>
  <div class="card">
    <h3>Mode</h3>
    <div id="mode" class="metric neutral">--</div>
    <div id="interval" class="sub">Scan interval: --</div>
  </div>
</div>
<script>
async function refresh() {
  try {
    const r = await fetch('/api/status');
    const d = await r.json();
    if (d.status === 'not_initialized') return;
    document.getElementById('status-dot').className = d.status === 'running' ? 'running' : 'stopped';
    const b = d.bankroll;
    document.getElementById('bankroll').textContent = '$' + b.current.toFixed(2);
    document.getElementById('bankroll').className = 'metric ' + (b.total_pnl >= 0 ? 'positive' : 'negative');
    document.getElementById('bankroll-pnl').textContent = 'PnL: $' + b.total_pnl.toFixed(2);
    document.getElementById('roi').textContent = b.roi_pct.toFixed(2) + '%';
    document.getElementById('roi').className = 'metric ' + (b.roi_pct >= 0 ? 'positive' : 'negative');
    document.getElementById('peak').textContent = 'Peak: $' + b.peak.toFixed(2);
    document.getElementById('daily-exp').textContent = '$' + d.risk.daily_exposure.toFixed(2);
    document.getElementById('daily-trades').textContent = 'Trades today: ' + d.risk.daily_trades;
    document.getElementById('drawdown').textContent = d.risk.drawdown_pct.toFixed(2) + '%';
    document.getElementById('drawdown').className = 'metric ' + (d.risk.drawdown_pct > 10 ? 'negative' : 'neutral');
    document.getElementById('circuit').textContent = 'Circuit breaker: ' + (d.risk.circuit_breaker_active ? 'ACTIVE' : 'off');
    document.getElementById('positions').textContent = d.risk.open_markets;
    document.getElementById('invested').textContent = 'Total invested: $' + d.risk.total_invested.toFixed(2);
    document.getElementById('mode').textContent = d.config.dry_run ? 'DRY RUN' : 'LIVE';
    document.getElementById('mode').className = 'metric ' + (d.config.dry_run ? 'neutral' : 'negative');
    document.getElementById('interval').textContent = 'Scan interval: ' + d.config.scan_interval + 's';
  } catch(e) { console.error(e); }
}
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>"""
