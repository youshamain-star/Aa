"""Unit tests for the bet sizer."""
import pytest
from config.settings import StrategyConfig
from strategy.bet_sizer import BetSizer
from strategy.ev_calculator import EVCalculator, EVResult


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
        ev = ev_calc.calculate(0.01, 0.03)
        result = sizer.calculate(ev, current_bankroll=1000.0)
        assert result.is_allowed
        assert 0.25 <= result.recommended_size <= 1.00

    def test_respects_max_bet(self, sizer, ev_calc):
        """Bet should never exceed max_bet_size."""
        ev = ev_calc.calculate(0.001, 0.01)  # very high Kelly
        result = sizer.calculate(ev, current_bankroll=100000.0)
        assert result.recommended_size <= sizer.config.max_bet_size

    def test_market_exposure_limit(self, sizer, ev_calc):
        """Should block trade when market exposure is maxed out."""
        ev = ev_calc.calculate(0.01, 0.03)
        max_exposure = 1000 * 0.005  # $5
        result = sizer.calculate(
            ev, current_bankroll=1000.0, current_market_exposure=max_exposure
        )
        assert not result.is_allowed
        assert "Market exposure limit" in result.reason

    def test_daily_exposure_limit(self, sizer, ev_calc):
        """Should block trade when daily exposure is maxed out."""
        ev = ev_calc.calculate(0.01, 0.03)
        max_daily = 1000 * 0.10  # $100
        result = sizer.calculate(
            ev, current_bankroll=1000.0, current_daily_exposure=max_daily
        )
        assert not result.is_allowed
        assert "Daily exposure limit" in result.reason

    def test_negative_ev_zero_size(self, sizer, ev_calc):
        """Negative EV should result in zero recommended size."""
        ev = ev_calc.calculate(0.05, 0.02)  # -EV
        result = sizer.calculate(ev, current_bankroll=1000.0)
        # Kelly is 0 for -EV, so size falls below min -> not allowed
        assert not result.is_allowed

    def test_small_bankroll(self, sizer, ev_calc):
        """With very small bankroll, limits kick in quickly."""
        ev = ev_calc.calculate(0.01, 0.03)
        result = sizer.calculate(ev, current_bankroll=10.0)
        # Max market exposure = 10 * 0.005 = $0.05, below min bet
        assert not result.is_allowed
