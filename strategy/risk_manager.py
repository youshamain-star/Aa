"""
Risk management module.

Enforces:
- Bankroll protection
- Drawdown limits
- Exposure limits
- Circuit breaker
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Optional

from config.settings import StrategyConfig

logger = logging.getLogger(__name__)


@dataclass
class RiskState:
    current_bankroll: float
    initial_bankroll: float
    peak_bankroll: float
    total_invested: float
    daily_exposure: float
    daily_trades: int
    drawdown_pct: float
    circuit_breaker_active: bool
    circuit_breaker_reason: Optional[str] = None
    market_exposures: dict[str, float] = field(default_factory=dict)
    _daily_reset_date: Optional[datetime] = field(default=None, repr=False)

    @property
    def total_pnl(self) -> float:
        return self.current_bankroll - self.initial_bankroll

    @property
    def roi_pct(self) -> float:
        if self.initial_bankroll == 0:
            return 0
        return (self.total_pnl / self.initial_bankroll) * 100


class RiskManager:
    """Enforces risk controls on the trading system."""

    def __init__(self, config: StrategyConfig):
        self.config = config
        self.state = RiskState(
            current_bankroll=config.initial_bankroll,
            initial_bankroll=config.initial_bankroll,
            peak_bankroll=config.initial_bankroll,
            total_invested=0,
            daily_exposure=0,
            daily_trades=0,
            drawdown_pct=0,
            circuit_breaker_active=False,
        )

    def check_can_trade(self) -> tuple[bool, str]:
        """Check if trading is allowed under current risk state."""
        self._maybe_reset_daily()

        if self.state.circuit_breaker_active:
            return False, f"Circuit breaker active: {self.state.circuit_breaker_reason}"

        # Check drawdown
        if self.state.peak_bankroll > 0:
            dd = (self.state.peak_bankroll - self.state.current_bankroll) / self.state.peak_bankroll
            self.state.drawdown_pct = dd
            if dd >= self.config.max_drawdown_pct:
                self._trigger_circuit_breaker(
                    f"Max drawdown exceeded: {dd:.1%} >= {self.config.max_drawdown_pct:.1%}"
                )
                return False, self.state.circuit_breaker_reason

        # Check loss from initial
        loss_pct = (self.state.initial_bankroll - self.state.current_bankroll) / self.state.initial_bankroll
        if loss_pct >= self.config.circuit_breaker_loss_pct:
            self._trigger_circuit_breaker(
                f"Loss limit exceeded: {loss_pct:.1%} >= {self.config.circuit_breaker_loss_pct:.1%}"
            )
            return False, self.state.circuit_breaker_reason

        # Check daily exposure
        max_daily = self.state.current_bankroll * self.config.max_daily_exposure_pct
        if self.state.daily_exposure >= max_daily:
            return False, f"Daily exposure limit reached: ${self.state.daily_exposure:.2f} >= ${max_daily:.2f}"

        return True, "OK"

    def check_market_exposure(self, condition_id: str) -> float:
        """Get current exposure for a specific market."""
        return self.state.market_exposures.get(condition_id, 0.0)

    def get_max_market_exposure(self) -> float:
        return self.state.current_bankroll * self.config.max_exposure_per_market_pct

    def record_trade(self, condition_id: str, cost: float):
        """Record a trade and update risk state."""
        self.state.daily_exposure += cost
        self.state.daily_trades += 1
        self.state.total_invested += cost
        self.state.current_bankroll -= cost

        current = self.state.market_exposures.get(condition_id, 0.0)
        self.state.market_exposures[condition_id] = current + cost

        logger.info(
            f"Trade recorded: ${cost:.2f} on {condition_id[:16]}... | "
            f"Bankroll: ${self.state.current_bankroll:.2f} | "
            f"Daily exposure: ${self.state.daily_exposure:.2f}"
        )

    def record_resolution(self, condition_id: str, payout: float, cost: float):
        """Record market resolution and update bankroll."""
        self.state.current_bankroll += payout

        if condition_id in self.state.market_exposures:
            self.state.market_exposures[condition_id] -= cost
            if self.state.market_exposures[condition_id] <= 0:
                del self.state.market_exposures[condition_id]

        # Update peak
        if self.state.current_bankroll > self.state.peak_bankroll:
            self.state.peak_bankroll = self.state.current_bankroll

        logger.info(
            f"Resolution: payout=${payout:.2f} cost=${cost:.2f} | "
            f"Bankroll: ${self.state.current_bankroll:.2f}"
        )

    def reset_circuit_breaker(self):
        """Manually reset the circuit breaker."""
        self.state.circuit_breaker_active = False
        self.state.circuit_breaker_reason = None
        logger.warning("Circuit breaker manually reset")

    def _trigger_circuit_breaker(self, reason: str):
        self.state.circuit_breaker_active = True
        self.state.circuit_breaker_reason = reason
        logger.critical(f"CIRCUIT BREAKER TRIGGERED: {reason}")

    def _maybe_reset_daily(self):
        now = datetime.now(timezone.utc)
        today = now.date()
        if self.state._daily_reset_date != today:
            self.state.daily_exposure = 0
            self.state.daily_trades = 0
            self.state._daily_reset_date = today
