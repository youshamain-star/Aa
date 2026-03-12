"""Unit tests for the risk manager."""
import pytest
from config.settings import StrategyConfig
from strategy.risk_manager import RiskManager


@pytest.fixture
def rm():
    config = StrategyConfig()
    return RiskManager(config)


class TestRiskManager:
    def test_initial_state(self, rm):
        assert rm.state.current_bankroll == 1000.0
        assert rm.state.circuit_breaker_active is False
        can, _ = rm.check_can_trade()
        assert can

    def test_record_trade(self, rm):
        rm.record_trade("market_1", 0.50)
        assert rm.state.current_bankroll == 999.50
        assert rm.state.daily_exposure == 0.50
        assert rm.state.daily_trades == 1
        assert rm.check_market_exposure("market_1") == 0.50

    def test_record_resolution_win(self, rm):
        rm.record_trade("market_1", 0.50)
        rm.record_resolution("market_1", payout=50.0, cost=0.50)
        assert rm.state.current_bankroll == pytest.approx(1049.50)

    def test_record_resolution_loss(self, rm):
        rm.record_trade("market_1", 0.50)
        rm.record_resolution("market_1", payout=0.0, cost=0.50)
        assert rm.state.current_bankroll == pytest.approx(999.50)

    def test_circuit_breaker_on_drawdown(self, rm):
        """Circuit breaker should trigger at 20% drawdown."""
        # Simulate 20% loss
        rm.state.current_bankroll = 800.0
        can, reason = rm.check_can_trade()
        assert not can
        assert rm.state.circuit_breaker_active
        assert "drawdown" in reason.lower() or "loss" in reason.lower()

    def test_circuit_breaker_reset(self, rm):
        rm.state.current_bankroll = 800.0
        rm.check_can_trade()
        assert rm.state.circuit_breaker_active

        rm.reset_circuit_breaker()
        assert not rm.state.circuit_breaker_active

    def test_daily_exposure_limit(self, rm):
        """Should block trading when daily exposure hits 10%."""
        from datetime import datetime, timezone
        # Set today's date so _maybe_reset_daily doesn't clear our exposure
        rm.state._daily_reset_date = datetime.now(timezone.utc).date()
        rm.state.daily_exposure = rm.state.current_bankroll * 0.10
        can, reason = rm.check_can_trade()
        assert not can
        assert "daily" in reason.lower() or "exposure" in reason.lower()

    def test_per_market_exposure(self, rm):
        max_mkt = 1000 * 0.005  # $5
        rm.record_trade("market_1", 3.0)
        rm.record_trade("market_1", 2.0)
        exposure = rm.check_market_exposure("market_1")
        assert exposure == 5.0
        assert exposure >= max_mkt

    def test_peak_bankroll_tracking(self, rm):
        rm.record_trade("m1", 0.50)
        rm.record_resolution("m1", payout=100.0, cost=0.50)
        # Bankroll went from 999.50 to 1099.50
        assert rm.state.peak_bankroll == pytest.approx(1099.50)
