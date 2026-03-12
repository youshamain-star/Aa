"""Unit tests for the market filter."""
import pytest
from datetime import datetime, timezone

from bot.scanner import MarketData
from config.settings import StrategyConfig
from strategy.market_filter import MarketFilter


def make_market(**kwargs) -> MarketData:
    defaults = dict(
        condition_id="cond_001",
        question="Will X happen?",
        description="Test market",
        category="test",
        end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
        outcome_yes_token_id="tok_yes",
        outcome_no_token_id="tok_no",
        probability_yes=0.01,
        probability_no=0.99,
        best_ask_yes=0.01,
        best_bid_yes=0.01,
        best_ask_no=0.99,
        best_bid_no=0.99,
        spread=0.0,
        liquidity_usd=1000.0,
        volume_24h=500.0,
        is_active=True,
        source_url="",
    )
    defaults.update(kwargs)
    return MarketData(**defaults)


@pytest.fixture
def mf():
    return MarketFilter(StrategyConfig())


class TestMarketFilter:
    def test_qualifies_longshot_yes(self, mf):
        """YES at 1% with sufficient liquidity should pass."""
        market = make_market(probability_yes=0.01, probability_no=0.99)
        results = mf.filter_markets([market])
        yes_results = [r for r in results if r.outcome == "yes"]
        assert len(yes_results) == 1
        assert yes_results[0].passes
        assert yes_results[0].payout_multiple == pytest.approx(100.0)

    def test_rejects_high_probability(self, mf):
        """5% probability should be rejected (above 2% threshold)."""
        market = make_market(probability_yes=0.05, probability_no=0.95)
        results = mf.filter_markets([market])
        # Neither 5% YES nor 95% NO should pass
        assert len(results) == 0

    def test_rejects_low_liquidity(self, mf):
        """Market with insufficient liquidity should be rejected."""
        market = make_market(
            probability_yes=0.01, probability_no=0.99,
            liquidity_usd=100.0,  # below 500 threshold
        )
        results = mf.filter_markets([market])
        assert len(results) == 0

    def test_both_outcomes_checked(self, mf):
        """Both YES and NO should be evaluated."""
        # YES = 1%, NO = 99% -> only YES qualifies
        market = make_market(probability_yes=0.01, probability_no=0.99)
        results = mf.filter_markets([market])
        assert all(r.outcome == "yes" for r in results)

    def test_inactive_market_rejected(self, mf):
        market = make_market(probability_yes=0.01, is_active=False)
        results = mf.filter_markets([market])
        assert len(results) == 0

    def test_multiple_markets(self, mf):
        markets = [
            make_market(condition_id="m1", probability_yes=0.005, liquidity_usd=2000),
            make_market(condition_id="m2", probability_yes=0.10, liquidity_usd=5000),
            make_market(condition_id="m3", probability_yes=0.015, liquidity_usd=800),
        ]
        results = mf.filter_markets(markets)
        cids = [r.market.condition_id for r in results]
        assert "m1" in cids  # 0.5% prob, good liquidity
        assert "m2" not in cids  # 10% too high
        assert "m3" in cids  # 1.5% prob, good liquidity
