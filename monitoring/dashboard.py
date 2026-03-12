"""
FastAPI monitoring dashboard.

Provides REST endpoints and a rich real-time HTML dashboard for:
- Portfolio status & bankroll tracking
- Live trade feed
- Performance metrics with charts
- Risk state & circuit breaker
- Bot activity log
"""
import logging
from collections import deque
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from config.settings import get_config
from strategy.risk_manager import RiskManager

logger = logging.getLogger(__name__)

app = FastAPI(title="Polymarket Trading Bot Dashboard", version="2.0.0")

# Global state (set by main.py)
_risk_manager: Optional[RiskManager] = None
_bot_start_time: Optional[datetime] = None

# In-memory stores for the dashboard
_trade_log: deque = deque(maxlen=200)
_equity_curve: deque = deque(maxlen=500)
_activity_log: deque = deque(maxlen=100)
_cycle_stats: dict = {"total_cycles": 0, "total_trades": 0, "total_opportunities": 0}


def set_risk_manager(rm: RiskManager):
    global _risk_manager
    _risk_manager = rm
    _equity_curve.append({
        "t": datetime.now(timezone.utc).isoformat(),
        "v": rm.state.current_bankroll,
    })


def set_start_time(t: datetime):
    global _bot_start_time
    _bot_start_time = t


def log_trade(trade_data: dict):
    """Called by orchestrator after each trade."""
    _trade_log.appendleft(trade_data)
    _cycle_stats["total_trades"] += 1


def log_activity(message: str, level: str = "info"):
    """Called by orchestrator for cycle events."""
    _activity_log.appendleft({
        "time": datetime.now(timezone.utc).strftime("%H:%M:%S"),
        "msg": message,
        "level": level,
    })


def log_cycle(n_opportunities: int):
    _cycle_stats["total_cycles"] += 1
    _cycle_stats["total_opportunities"] += n_opportunities
    if _risk_manager:
        _equity_curve.append({
            "t": datetime.now(timezone.utc).isoformat(),
            "v": _risk_manager.state.current_bankroll,
        })


# ── API Endpoints ──────────────────────────────────────────

@app.get("/")
async def index():
    return HTMLResponse(DASHBOARD_HTML)


@app.get("/api/status")
async def get_status():
    if _risk_manager is None:
        return {"status": "not_initialized"}

    state = _risk_manager.state
    uptime = (datetime.now(timezone.utc) - _bot_start_time).total_seconds() if _bot_start_time else 0
    return {
        "status": "running" if not state.circuit_breaker_active else "circuit_breaker",
        "uptime_seconds": uptime,
        "bankroll": {
            "current": round(state.current_bankroll, 2),
            "initial": round(state.initial_bankroll, 2),
            "peak": round(state.peak_bankroll, 2),
            "total_pnl": round(state.total_pnl, 2),
            "roi_pct": round(state.roi_pct, 2),
        },
        "risk": {
            "drawdown_pct": round(state.drawdown_pct * 100, 2),
            "daily_exposure": round(state.daily_exposure, 2),
            "daily_trades": state.daily_trades,
            "total_invested": round(state.total_invested, 2),
            "open_markets": len(state.market_exposures),
            "circuit_breaker_active": state.circuit_breaker_active,
            "circuit_breaker_reason": state.circuit_breaker_reason,
        },
        "config": {
            "dry_run": get_config().bot.dry_run,
            "environment": get_config().bot.environment.value,
            "scan_interval": get_config().bot.scan_interval_seconds,
        },
        "cycles": _cycle_stats,
    }


@app.get("/api/positions")
async def get_positions():
    if _risk_manager is None:
        return {"positions": []}
    positions = [
        {"condition_id": cid, "exposure": round(exp, 2)}
        for cid, exp in _risk_manager.state.market_exposures.items()
    ]
    return {"positions": positions, "count": len(positions)}


@app.get("/api/trades")
async def get_trades():
    return {"trades": list(_trade_log), "count": len(_trade_log)}


@app.get("/api/equity")
async def get_equity():
    return {"data": list(_equity_curve)}


@app.get("/api/activity")
async def get_activity():
    return {"logs": list(_activity_log)}


@app.get("/api/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat()}


# ── Dashboard HTML ─────────────────────────────────────────

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Polymarket Bot Dashboard</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<script src="https://cdn.jsdelivr.net/npm/chart.js@4/dist/chart.umd.min.js"></script>
<style>
:root {
  --bg: #0b0e14;
  --card: #141820;
  --border: #1e2430;
  --accent: #3b82f6;
  --green: #22c55e;
  --red: #ef4444;
  --yellow: #eab308;
  --text: #e2e8f0;
  --muted: #64748b;
  --radius: 10px;
}
* { margin:0; padding:0; box-sizing:border-box; }
body { font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--text); min-height:100vh; }

/* Header */
.hdr { background:var(--card); border-bottom:1px solid var(--border); padding:16px 28px; display:flex; align-items:center; justify-content:space-between; }
.hdr-left { display:flex; align-items:center; gap:12px; }
.hdr h1 { font-size:1.15rem; font-weight:600; letter-spacing:-0.02em; }
.dot { width:10px; height:10px; border-radius:50%; }
.dot.on { background:var(--green); box-shadow:0 0 8px var(--green); }
.dot.off { background:var(--red); box-shadow:0 0 8px var(--red); }
.badge { font-size:.7rem; padding:3px 10px; border-radius:20px; font-weight:600; text-transform:uppercase; letter-spacing:.04em; }
.badge.dry { background:rgba(59,130,246,.15); color:var(--accent); }
.badge.live { background:rgba(239,68,68,.15); color:var(--red); }
.hdr-right { display:flex; align-items:center; gap:16px; font-size:.8rem; color:var(--muted); }

/* Metrics Row */
.metrics { display:grid; grid-template-columns:repeat(6,1fr); gap:12px; padding:16px 28px; }
@media(max-width:1100px){ .metrics{grid-template-columns:repeat(3,1fr);} }
@media(max-width:600px){ .metrics{grid-template-columns:repeat(2,1fr);} }
.m-card { background:var(--card); border:1px solid var(--border); border-radius:var(--radius); padding:16px 18px; }
.m-label { font-size:.7rem; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; margin-bottom:6px; }
.m-val { font-size:1.5rem; font-weight:700; letter-spacing:-0.03em; }
.m-sub { font-size:.75rem; color:var(--muted); margin-top:3px; }
.up { color:var(--green); }
.dn { color:var(--red); }
.nt { color:var(--accent); }

/* Main Grid */
.main { display:grid; grid-template-columns:1fr 1fr; gap:12px; padding:0 28px 20px; }
@media(max-width:900px){ .main{grid-template-columns:1fr;} }
.panel { background:var(--card); border:1px solid var(--border); border-radius:var(--radius); padding:18px; display:flex; flex-direction:column; }
.panel.wide { grid-column: span 2; }
@media(max-width:900px){ .panel.wide{grid-column:span 1;} }
.p-title { font-size:.8rem; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; margin-bottom:14px; font-weight:600; }

/* Chart */
.chart-wrap { position:relative; height:220px; }

/* Trade Table */
.t-table { width:100%; font-size:.78rem; border-collapse:collapse; }
.t-table th { text-align:left; color:var(--muted); font-weight:500; padding:6px 8px; border-bottom:1px solid var(--border); font-size:.7rem; text-transform:uppercase; }
.t-table td { padding:7px 8px; border-bottom:1px solid var(--border); white-space:nowrap; }
.t-table tr:last-child td { border-bottom:none; }
.t-table .outcome { padding:2px 8px; border-radius:4px; font-weight:600; font-size:.7rem; }
.t-table .outcome.yes { background:rgba(34,197,94,.12); color:var(--green); }
.t-table .outcome.no { background:rgba(239,68,68,.12); color:var(--red); }
.scroll-box { max-height:320px; overflow-y:auto; flex:1; }
.scroll-box::-webkit-scrollbar { width:4px; }
.scroll-box::-webkit-scrollbar-thumb { background:var(--border); border-radius:4px; }

/* Activity Log */
.log-entry { padding:5px 0; font-size:.78rem; border-bottom:1px solid var(--border); display:flex; gap:10px; }
.log-entry:last-child { border-bottom:none; }
.log-time { color:var(--muted); font-family:monospace; min-width:60px; }
.log-msg { flex:1; word-break:break-word; }
.log-warn { color:var(--yellow); }
.log-error { color:var(--red); }

/* Positions */
.pos-bar { display:flex; align-items:center; gap:10px; padding:6px 0; border-bottom:1px solid var(--border); font-size:.8rem; }
.pos-bar:last-child { border-bottom:none; }
.pos-id { font-family:monospace; color:var(--muted); font-size:.72rem; flex:1; overflow:hidden; text-overflow:ellipsis; }
.pos-val { font-weight:600; color:var(--accent); }

/* Empty state */
.empty { text-align:center; padding:40px 20px; color:var(--muted); font-size:.85rem; }
.empty-icon { font-size:2rem; margin-bottom:8px; }

/* Footer */
.ftr { text-align:center; padding:16px; font-size:.7rem; color:var(--muted); }
</style>
</head>
<body>

<div class="hdr">
  <div class="hdr-left">
    <div class="dot off" id="dot"></div>
    <h1>Polymarket Micro-Bet Bot</h1>
    <span class="badge dry" id="mode-badge">DRY RUN</span>
  </div>
  <div class="hdr-right">
    <span id="uptime">Uptime: --</span>
    <span id="cycle-info">Cycles: 0</span>
  </div>
</div>

<div class="metrics">
  <div class="m-card">
    <div class="m-label">Bankroll</div>
    <div class="m-val nt" id="bankroll">$--</div>
    <div class="m-sub" id="initial">Initial: $--</div>
  </div>
  <div class="m-card">
    <div class="m-label">PnL</div>
    <div class="m-val nt" id="pnl">$--</div>
    <div class="m-sub" id="roi">ROI: --%</div>
  </div>
  <div class="m-card">
    <div class="m-label">Drawdown</div>
    <div class="m-val nt" id="dd">--%</div>
    <div class="m-sub" id="peak">Peak: $--</div>
  </div>
  <div class="m-card">
    <div class="m-label">Daily Exposure</div>
    <div class="m-val nt" id="dexp">$--</div>
    <div class="m-sub" id="dtrades">Trades today: --</div>
  </div>
  <div class="m-card">
    <div class="m-label">Open Markets</div>
    <div class="m-val nt" id="open">0</div>
    <div class="m-sub" id="invested">Invested: $--</div>
  </div>
  <div class="m-card">
    <div class="m-label">Circuit Breaker</div>
    <div class="m-val up" id="cb">OFF</div>
    <div class="m-sub" id="cb-reason">&nbsp;</div>
  </div>
</div>

<div class="main">
  <!-- Equity Chart -->
  <div class="panel wide">
    <div class="p-title">Equity Curve</div>
    <div class="chart-wrap"><canvas id="eqChart"></canvas></div>
  </div>

  <!-- Recent Trades -->
  <div class="panel">
    <div class="p-title">Recent Trades</div>
    <div class="scroll-box" id="trades-box">
      <div class="empty"><div class="empty-icon">&#9202;</div>Waiting for first trade...</div>
    </div>
  </div>

  <!-- Activity Log -->
  <div class="panel">
    <div class="p-title">Activity Log</div>
    <div class="scroll-box" id="log-box">
      <div class="empty"><div class="empty-icon">&#9881;</div>Bot starting up...</div>
    </div>
  </div>

  <!-- Open Positions -->
  <div class="panel">
    <div class="p-title">Open Positions</div>
    <div class="scroll-box" id="pos-box">
      <div class="empty"><div class="empty-icon">&#128203;</div>No open positions</div>
    </div>
  </div>

  <!-- Strategy Config -->
  <div class="panel">
    <div class="p-title">Strategy Config</div>
    <div id="config-box" style="font-size:.82rem;line-height:1.9">
      Loading...
    </div>
  </div>
</div>

<div class="ftr">Polymarket Micro-Bet Trading System &mdash; Auto-refreshes every 3s</div>

<script>
// ── Equity Chart Setup ──
const ctx = document.getElementById('eqChart').getContext('2d');
const eqChart = new Chart(ctx, {
  type: 'line',
  data: { labels: [], datasets: [{
    label: 'Bankroll',
    data: [],
    borderColor: '#3b82f6',
    backgroundColor: 'rgba(59,130,246,0.08)',
    fill: true,
    tension: 0.3,
    pointRadius: 2,
    pointHoverRadius: 5,
    borderWidth: 2,
  }]},
  options: {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false } },
    scales: {
      x: { display: true, grid: { color:'#1e2430' }, ticks: { color:'#64748b', font:{size:10}, maxTicksLimit:10 } },
      y: { grid: { color:'#1e2430' }, ticks: { color:'#64748b', font:{size:10}, callback: v=>'$'+v.toFixed(0) } }
    },
    interaction: { intersect: false, mode: 'index' },
  }
});

function fmtTime(iso) {
  if (!iso) return '--';
  const d = new Date(iso);
  return d.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
}

function fmtUptime(s) {
  if (!s) return '--';
  const h = Math.floor(s/3600);
  const m = Math.floor((s%3600)/60);
  const sec = Math.floor(s%60);
  return (h>0 ? h+'h ':'') + m+'m ' + sec+'s';
}

// ── Refresh Loop ──
async function refresh() {
  try {
    const [statusR, tradesR, equityR, activityR, posR] = await Promise.all([
      fetch('/api/status'), fetch('/api/trades'), fetch('/api/equity'),
      fetch('/api/activity'), fetch('/api/positions'),
    ]);
    const status = await statusR.json();
    const trades = await tradesR.json();
    const equity = await equityR.json();
    const activity = await activityR.json();
    const positions = await posR.json();

    if (status.status === 'not_initialized') return;

    // Header
    const running = status.status === 'running';
    document.getElementById('dot').className = 'dot ' + (running ? 'on' : 'off');
    const isDry = status.config.dry_run;
    const mb = document.getElementById('mode-badge');
    mb.textContent = isDry ? 'DRY RUN' : 'LIVE';
    mb.className = 'badge ' + (isDry ? 'dry' : 'live');
    document.getElementById('uptime').textContent = 'Uptime: ' + fmtUptime(status.uptime_seconds);
    document.getElementById('cycle-info').textContent = 'Cycles: ' + (status.cycles?.total_cycles||0);

    // Metrics
    const b = status.bankroll;
    const r = status.risk;
    document.getElementById('bankroll').textContent = '$' + b.current.toFixed(2);
    document.getElementById('bankroll').className = 'm-val ' + (b.total_pnl>=0?'up':'dn');
    document.getElementById('initial').textContent = 'Initial: $' + b.initial.toFixed(2);
    document.getElementById('pnl').textContent = (b.total_pnl>=0?'+':'') + '$' + b.total_pnl.toFixed(2);
    document.getElementById('pnl').className = 'm-val ' + (b.total_pnl>=0?'up':'dn');
    document.getElementById('roi').textContent = 'ROI: ' + (b.roi_pct>=0?'+':'') + b.roi_pct.toFixed(2) + '%';
    document.getElementById('dd').textContent = r.drawdown_pct.toFixed(2) + '%';
    document.getElementById('dd').className = 'm-val ' + (r.drawdown_pct>10?'dn':r.drawdown_pct>5?'nt':'up');
    document.getElementById('peak').textContent = 'Peak: $' + b.peak.toFixed(2);
    document.getElementById('dexp').textContent = '$' + r.daily_exposure.toFixed(2);
    document.getElementById('dtrades').textContent = 'Trades today: ' + r.daily_trades;
    document.getElementById('open').textContent = r.open_markets;
    document.getElementById('invested').textContent = 'Invested: $' + r.total_invested.toFixed(2);
    const cbEl = document.getElementById('cb');
    cbEl.textContent = r.circuit_breaker_active ? 'ACTIVE' : 'OFF';
    cbEl.className = 'm-val ' + (r.circuit_breaker_active ? 'dn' : 'up');
    document.getElementById('cb-reason').textContent = r.circuit_breaker_reason || '';

    // Equity Chart
    if (equity.data && equity.data.length > 0) {
      eqChart.data.labels = equity.data.map(p => fmtTime(p.t));
      eqChart.data.datasets[0].data = equity.data.map(p => p.v);
      eqChart.update('none');
    }

    // Trades Table
    const tbox = document.getElementById('trades-box');
    if (trades.trades && trades.trades.length > 0) {
      let html = '<table class="t-table"><thead><tr><th>Time</th><th>Market</th><th>Side</th><th>Cost</th><th>Payout</th><th>EV</th></tr></thead><tbody>';
      trades.trades.slice(0, 50).forEach(t => {
        const outcomeClass = (t.outcome||'yes').toLowerCase();
        html += '<tr>'
          + '<td>' + (t.time||'--') + '</td>'
          + '<td title="'+(t.question||'')+'">' + (t.question||t.condition_id||'--').substring(0,40) + '</td>'
          + '<td><span class="outcome '+outcomeClass+'">'+(t.outcome||'YES').toUpperCase()+'</span></td>'
          + '<td>$' + (t.cost||0).toFixed(2) + '</td>'
          + '<td>' + (t.payout_multiple||0).toFixed(0) + 'x</td>'
          + '<td class="'+(t.ev>0?'up':'dn')+'">'+((t.ev||0)>=0?'+':'')+(t.ev||0).toFixed(4)+'</td>'
          + '</tr>';
      });
      html += '</tbody></table>';
      tbox.innerHTML = html;
    }

    // Activity Log
    const lbox = document.getElementById('log-box');
    if (activity.logs && activity.logs.length > 0) {
      let html = '';
      activity.logs.slice(0, 40).forEach(l => {
        const cls = l.level === 'error' ? 'log-error' : l.level === 'warning' ? 'log-warn' : '';
        html += '<div class="log-entry"><span class="log-time">' + l.time + '</span><span class="log-msg '+cls+'">' + l.msg + '</span></div>';
      });
      lbox.innerHTML = html;
    }

    // Positions
    const pbox = document.getElementById('pos-box');
    if (positions.positions && positions.positions.length > 0) {
      let html = '';
      positions.positions.forEach(p => {
        html += '<div class="pos-bar"><span class="pos-id">' + p.condition_id + '</span><span class="pos-val">$' + p.exposure.toFixed(2) + '</span></div>';
      });
      pbox.innerHTML = html;
    } else {
      pbox.innerHTML = '<div class="empty"><div class="empty-icon">&#128203;</div>No open positions</div>';
    }

    // Config
    document.getElementById('config-box').innerHTML =
      '<div><b>Mode:</b> ' + (isDry ? 'Dry Run (simulated)' : '<span class="dn">LIVE TRADING</span>') + '</div>'
      + '<div><b>Environment:</b> ' + status.config.environment + '</div>'
      + '<div><b>Scan Interval:</b> ' + status.config.scan_interval + 's</div>'
      + '<div><b>Total Cycles:</b> ' + (status.cycles?.total_cycles||0) + '</div>'
      + '<div><b>Total Trades:</b> ' + (status.cycles?.total_trades||0) + '</div>'
      + '<div><b>Opportunities Found:</b> ' + (status.cycles?.total_opportunities||0) + '</div>';

  } catch(e) { console.error('Refresh error:', e); }
}

refresh();
setInterval(refresh, 3000);
</script>
</body>
</html>"""
