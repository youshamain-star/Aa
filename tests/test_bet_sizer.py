"""Unit tests for the bet sizer ($10 bankroll, trending strategy)."""
import pytest
from config.settings import StrategyConfig
from strategy.bet_sizer import BetSizer
from strategy.ev_calculator import EVCalculator


@pytest.fixture
def config():
    return StrategyConfig()


@pytest.fixture
def sizer(config):
    return BetSizer(config)


@pytest.fixture
def ev_calc():
    return EVCalculator()


class TestBetSizer:
    def test_basic_sizing(self, sizer, ev_calc):
        """Should return a size within min/max bounds."""
        ev = ev_calc.calculate(0.40, 0.50)
        result = sizer.calculate(ev, current_bankroll=10.0)
        assert result.is_allowed
        assert 0.25 <= result.recommended_size <= 1.00

    def test_respects_max_bet(self, sizer, ev_calc):
        """Bet should never exceed max_bet_size."""
        ev = ev_calc.calculate(0.10, 0.30)  # high Kelly
        result = sizer.calculate(ev, current_bankroll=10.0)
        assert result.recommended_size <= sizer.config.max_bet_size

    def test_market_exposure_limit(self, sizer, ev_calc):
        """Should block trade when market exposure is maxed out."""
        ev = ev_calc.calculate(0.40, 0.50)
        max_exposure = 10 * 0.15  # $1.50
        result = sizer.calculate(
            ev, current_bankroll=10.0, current_market_exposure=max_exposure
        )
        assert not result.is_allowed
        assert "Market exposure limit" in result.reason

    def test_daily_exposure_limit(self, sizer, ev_calc):
        """Should block trade when daily exposure is maxed out."""
        ev = ev_calc.calculate(0.40, 0.50)
        max_daily = 10 * 0.50  # $5.00
        result = sizer.calculate(
            ev, current_bankroll=10.0, current_daily_exposure=max_daily
        )
        assert not result.is_allowed
        assert "Daily exposure limit" in result.reason

    def test_negative_ev_zero_size(self, sizer, ev_calc):
        """Negative EV should result in not allowed."""
        ev = ev_calc.calculate(0.50, 0.30)  # -EV
        result = sizer.calculate(ev, current_bankroll=10.0)
        assert not result.is_allowed

    def test_small_bankroll_works(self, sizer, ev_calc):
        """With $10 bankroll and 15% per-market exposure, trading should work."""
        ev = ev_calc.calculate(0.40, 0.50)
        result = sizer.calculate(ev, current_bankroll=10.0)
        # max_market_exposure = 10 * 0.15 = $1.50, above $0.25 min
        assert result.is_allowed
