"""Unit tests for the market filter (trending high-volume, short-expiry)."""
import pytest
from datetime import datetime, timezone, timedelta

from bot.scanner import MarketData
from config.settings import StrategyConfig
from strategy.market_filter import MarketFilter


def make_market(**kwargs) -> MarketData:
    defaults = dict(
        condition_id="cond_001",
        question="Will X happen?",
        description="Test market",
        category="test",
        end_date=datetime.now(timezone.utc) + timedelta(hours=12),
        outcome_yes_token_id="tok_yes",
        outcome_no_token_id="tok_no",
        probability_yes=0.40,
        probability_no=0.60,
        best_ask_yes=0.40,
        best_bid_yes=0.40,
        best_ask_no=0.60,
        best_bid_no=0.60,
        spread=0.0,
        liquidity_usd=5000.0,
        volume_24h=2000000.0,
        is_active=True,
        source_url="",
    )
    defaults.update(kwargs)
    return MarketData(**defaults)


@pytest.fixture
def mf():
    return MarketFilter(StrategyConfig())


class TestMarketFilter:
    def test_qualifies_trending_market(self, mf):
        """High-volume market expiring within 24h should pass."""
        market = make_market(volume_24h=2000000.0)
        results = mf.filter_markets([market])
        assert len(results) >= 1
        assert all(r.passes for r in results)

    def test_rejects_low_volume(self, mf):
        """Market with volume below $1M should be rejected."""
        market = make_market(volume_24h=100000.0)
        results = mf.filter_markets([market])
        assert len(results) == 0

    def test_rejects_far_expiry(self, mf):
        """Market expiring in 7 days should be rejected."""
        market = make_market(
            end_date=datetime.now(timezone.utc) + timedelta(days=7)
        )
        results = mf.filter_markets([market])
        assert len(results) == 0

    def test_rejects_no_end_date(self, mf):
        """Market with no end date should be rejected."""
        market = make_market(end_date=None)
        results = mf.filter_markets([market])
        assert len(results) == 0

    def test_rejects_expired_market(self, mf):
        """Market that already expired should be rejected."""
        market = make_market(
            end_date=datetime.now(timezone.utc) - timedelta(hours=1)
        )
        results = mf.filter_markets([market])
        assert len(results) == 0

    def test_both_outcomes_checked(self, mf):
        """Both YES and NO outcomes should be evaluated."""
        market = make_market(probability_yes=0.40, probability_no=0.60)
        results = mf.filter_markets([market])
        outcomes = {r.outcome for r in results}
        assert "yes" in outcomes
        assert "no" in outcomes

    def test_inactive_market_rejected(self, mf):
        market = make_market(is_active=False)
        results = mf.filter_markets([market])
        assert len(results) == 0

    def test_sorted_by_volume(self, mf):
        """Results should be sorted by volume descending."""
        markets = [
            make_market(condition_id="low", volume_24h=1500000.0),
            make_market(condition_id="high", volume_24h=5000000.0),
            make_market(condition_id="mid", volume_24h=3000000.0),
        ]
        results = mf.filter_markets(markets)
        volumes = [r.market.volume_24h for r in results]
        assert volumes == sorted(volumes, reverse=True)

    def test_multiple_markets(self, mf):
        """Only qualifying markets should pass."""
        markets = [
            make_market(condition_id="m1", volume_24h=2000000.0),  # passes
            make_market(condition_id="m2", volume_24h=100000.0),  # low volume
            make_market(
                condition_id="m3",
                volume_24h=3000000.0,
                end_date=datetime.now(timezone.utc) + timedelta(days=30),
            ),  # far expiry
        ]
        results = mf.filter_markets(markets)
        cids = [r.market.condition_id for r in results]
        assert "m1" in cids
        assert "m2" not in cids
        assert "m3" not in cids
