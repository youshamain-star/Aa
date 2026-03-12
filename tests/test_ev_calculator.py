"""Unit tests for the EV calculator."""
import pytest
from strategy.ev_calculator import EVCalculator


@pytest.fixture
def calc():
    return EVCalculator()


class TestEVCalculator:
    def test_positive_ev_longshot(self, calc):
        """A mispriced long-shot should have positive EV."""
        result = calc.calculate(
            market_probability=0.01,  # market says 1%
            model_probability=0.025,  # we think 2.5%
        )
        assert result.is_positive_ev
        assert result.expected_value > 0
        assert result.payout_multiple == pytest.approx(100.0, rel=0.01)
        assert result.edge == pytest.approx(0.015)

    def test_negative_ev(self, calc):
        """Overpriced market should have negative EV."""
        result = calc.calculate(
            market_probability=0.05,
            model_probability=0.03,
        )
        assert not result.is_positive_ev
        assert result.expected_value < 0

    def test_fair_price(self, calc):
        """When model matches market, EV should be approximately zero."""
        result = calc.calculate(
            market_probability=0.01,
            model_probability=0.01,
        )
        assert result.expected_value == pytest.approx(0.0, abs=0.001)

    def test_kelly_fraction_positive(self, calc):
        """Kelly fraction should be positive for +EV bets."""
        result = calc.calculate(
            market_probability=0.01,
            model_probability=0.03,
        )
        assert result.kelly_fraction > 0

    def test_kelly_fraction_zero_for_neg_ev(self, calc):
        """Kelly fraction should be zero for -EV bets."""
        result = calc.calculate(
            market_probability=0.05,
            model_probability=0.02,
        )
        assert result.kelly_fraction == 0.0

    def test_extreme_longshot(self, calc):
        """Very low probability with huge payout multiple."""
        result = calc.calculate(
            market_probability=0.001,
            model_probability=0.003,
        )
        assert result.payout_multiple == pytest.approx(1000.0, rel=0.01)
        assert result.is_positive_ev

    def test_custom_cost(self, calc):
        """Test with explicit cost different from market probability."""
        result = calc.calculate(
            market_probability=0.01,
            model_probability=0.02,
            cost_per_share=0.015,
        )
        assert result.cost == 0.015
        # EV = 0.02 * 1.0 - 0.015 = 0.005
        assert result.expected_value == pytest.approx(0.005, abs=0.001)

    def test_portfolio_ev(self, calc):
        """Test portfolio-level EV aggregation."""
        results = [
            calc.calculate(0.01, 0.02),
            calc.calculate(0.01, 0.03),
            calc.calculate(0.05, 0.02),  # negative EV
        ]
        portfolio = calc.calculate_portfolio_ev(results)
        assert portfolio["total_bets"] == 3
        assert portfolio["positive_ev_count"] == 2
        assert portfolio["total_ev"] > -0.01  # net positive or near zero
