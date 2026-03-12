"""Unit tests for the backtesting engine (trending strategy)."""
import pytest
from config.settings import StrategyConfig
from backtesting.simulator import BacktestEngine


@pytest.fixture
def engine():
    return BacktestEngine(StrategyConfig())


class TestBacktestEngine:
    def test_generates_markets(self, engine):
        markets = engine.generate_synthetic_markets(n_markets=100)
        assert len(markets) == 100
        assert all(0 < m.market_probability < 1 for m in markets)
        assert all(0 < m.true_probability < 1 for m in markets)
        assert all(m.volume_24h > 0 for m in markets)
        assert all(m.hours_to_expiry >= 0 for m in markets)

    def test_deterministic_seed(self, engine):
        m1 = engine.generate_synthetic_markets(n_markets=50, seed=123)
        m2 = engine.generate_synthetic_markets(n_markets=50, seed=123)
        assert [m.market_probability for m in m1] == [m.market_probability for m in m2]

    def test_backtest_runs(self, engine):
        markets = engine.generate_synthetic_markets(n_markets=1000)
        result = engine.run(markets, initial_bankroll=10.0)
        assert result.total_trades > 0
        assert result.final_bankroll > 0
        assert 0 <= result.win_rate <= 1
        assert result.max_drawdown_pct >= 0

    def test_backtest_with_ai_signals(self, engine):
        markets = engine.generate_synthetic_markets(n_markets=1000)
        result = engine.run(markets, initial_bankroll=10.0, use_ai_signal=True)
        assert result.total_trades > 0

    def test_circuit_breaker_stops_backtest(self):
        """With tight circuit breaker, should stop early."""
        config = StrategyConfig(
            circuit_breaker_loss_pct=0.05,  # very tight 5%
        )
        engine = BacktestEngine(config)
        markets = engine.generate_synthetic_markets(n_markets=5000)
        result = engine.run(markets, initial_bankroll=10.0)
        # Should have stopped early due to circuit breaker
        assert result.final_bankroll >= 10 * 0.75

    def test_empty_result(self, engine):
        result = engine.run([], initial_bankroll=10.0)
        assert result.total_trades == 0
        assert result.final_bankroll == 10.0
