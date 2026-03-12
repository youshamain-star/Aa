"""
End-to-end test: validates the complete pipeline for trending strategy.

1. Create test markets (high volume, near expiry)
2. Filter for trending opportunities
3. Calculate EV with simulated signals
4. Size bets for $10 bankroll
5. Execute dry-run orders
6. Validate results
"""
import pytest
from datetime import datetime, timezone, timedelta

from bot.scanner import MarketData
from strategy.market_filter import MarketFilter
from strategy.ev_calculator import EVCalculator
from strategy.bet_sizer import BetSizer
from strategy.risk_manager import RiskManager
from execution.order_executor import OrderExecutor, OrderRequest, OrderSide
from config.settings import StrategyConfig, PolymarketConfig


def _make_test_markets() -> list[MarketData]:
    """Create test markets simulating trending Polymarket data."""
    now = datetime.now(timezone.utc)
    return [
        MarketData(
            condition_id="e2e_001",
            question="Will the Fed cut rates this week?",
            description="Trending finance market",
            category="finance",
            end_date=now + timedelta(hours=8),
            outcome_yes_token_id="tok_yes_001",
            outcome_no_token_id="tok_no_001",
            probability_yes=0.35,
            probability_no=0.65,
            best_ask_yes=0.35,
            best_bid_yes=0.34,
            best_ask_no=0.66,
            best_bid_no=0.65,
            spread=0.01,
            liquidity_usd=50000.0,
            volume_24h=3000000.0,
            is_active=True,
            source_url="test",
        ),
        MarketData(
            condition_id="e2e_002",
            question="Will BTC close above $100k today?",
            description="Trending crypto market",
            category="crypto",
            end_date=now + timedelta(hours=16),
            outcome_yes_token_id="tok_yes_002",
            outcome_no_token_id="tok_no_002",
            probability_yes=0.55,
            probability_no=0.45,
            best_ask_yes=0.55,
            best_bid_yes=0.54,
            best_ask_no=0.46,
            best_bid_no=0.45,
            spread=0.01,
            liquidity_usd=80000.0,
            volume_24h=5000000.0,
            is_active=True,
            source_url="test",
        ),
        MarketData(
            condition_id="e2e_003",
            question="Will it rain in NYC tomorrow?",
            description="Low volume market - should be filtered",
            category="weather",
            end_date=now + timedelta(hours=10),
            outcome_yes_token_id="tok_yes_003",
            outcome_no_token_id="tok_no_003",
            probability_yes=0.60,
            probability_no=0.40,
            best_ask_yes=0.60,
            best_bid_yes=0.59,
            best_ask_no=0.41,
            best_bid_no=0.40,
            spread=0.01,
            liquidity_usd=1000.0,
            volume_24h=50000.0,  # Too low volume
            is_active=True,
            source_url="test",
        ),
        MarketData(
            condition_id="e2e_004",
            question="Will S&P 500 gain 5% this quarter?",
            description="Far expiry - should be filtered",
            category="finance",
            end_date=now + timedelta(days=60),
            outcome_yes_token_id="tok_yes_004",
            outcome_no_token_id="tok_no_004",
            probability_yes=0.35,
            probability_no=0.65,
            best_ask_yes=0.35,
            best_bid_yes=0.34,
            best_ask_no=0.66,
            best_bid_no=0.65,
            spread=0.01,
            liquidity_usd=50000.0,
            volume_24h=2000000.0,  # Good volume but far expiry
            is_active=True,
            source_url="test",
        ),
    ]


class TestE2EPipeline:
    """End-to-end pipeline test for trending strategy."""

    def test_full_pipeline(self):
        config = StrategyConfig()
        markets = _make_test_markets()

        # Step 1: Filter markets
        market_filter = MarketFilter(config)
        opportunities = market_filter.filter_markets(markets)
        assert len(opportunities) > 0, "Should find at least one opportunity"
        assert all(opp.passes for opp in opportunities)

        # e2e_003 (low volume) and e2e_004 (far expiry) should be filtered out
        opp_ids = [o.market.condition_id for o in opportunities]
        assert "e2e_003" not in opp_ids
        assert "e2e_004" not in opp_ids
        assert "e2e_001" in opp_ids
        assert "e2e_002" in opp_ids

        # Step 2: Simulate AI signals (model thinks probability is slightly higher)
        ev_calc = EVCalculator()
        ev_results = []
        for opp in opportunities:
            model_prob = min(opp.probability * 1.2, 0.99)
            ev = ev_calc.calculate(
                market_probability=opp.probability,
                model_probability=model_prob,
                cost_per_share=opp.probability,
            )
            ev_results.append((opp, ev))

        positive_ev = [(opp, ev) for opp, ev in ev_results if ev.is_positive_ev]
        assert len(positive_ev) > 0, "Should have positive EV opportunities"

        # Step 3: Size bets
        bet_sizer = BetSizer(config)
        risk_mgr = RiskManager(config)
        trades_executed = []

        for opp, ev in positive_ev:
            bet = bet_sizer.calculate(
                ev_result=ev,
                current_bankroll=risk_mgr.state.current_bankroll,
                current_market_exposure=risk_mgr.check_market_exposure(opp.market.condition_id),
                current_daily_exposure=risk_mgr.state.daily_exposure,
            )
            if not bet.is_allowed:
                continue

            assert bet.recommended_size >= config.min_bet_size
            assert bet.recommended_size <= config.max_bet_size

            trades_executed.append({
                "market": opp.market.condition_id,
                "outcome": opp.outcome,
                "cost": bet.recommended_size,
                "ev": ev.expected_value,
            })

            risk_mgr.record_trade(opp.market.condition_id, bet.recommended_size)

        assert len(trades_executed) > 0, "Should execute at least one trade"

        # Step 4: Validate risk state
        assert risk_mgr.state.current_bankroll < config.initial_bankroll
        assert risk_mgr.state.daily_exposure > 0

        # Step 5: Validate daily limit
        total_cost = sum(t["cost"] for t in trades_executed)
        max_daily = config.initial_bankroll * config.max_daily_exposure_pct
        assert total_cost <= max_daily

    def test_pipeline_with_dry_run_executor(self):
        """Test the executor component in dry-run mode."""
        import asyncio

        async def _run():
            executor = OrderExecutor(PolymarketConfig(), dry_run=True)

            order = OrderRequest(
                token_id="test_token_123",
                side=OrderSide.BUY,
                price=0.40,
                size=2.5,
            )

            response = await executor.place_order(order)
            assert response.status == "FILLED"
            assert response.is_dry_run is True
            assert response.filled_size == 2.5
            assert response.avg_price == 0.40

            await executor.close()

        asyncio.run(_run())

    def test_circuit_breaker_in_pipeline(self):
        """Ensure circuit breaker halts trading at 20% loss ($2 on $10)."""
        config = StrategyConfig()
        risk_mgr = RiskManager(config)

        # Simulate losses until circuit breaker triggers
        for i in range(10):
            risk_mgr.record_trade(f"loss_{i}", 0.50)
            risk_mgr.record_resolution(f"loss_{i}", payout=0.0, cost=0.50)

        can_trade, reason = risk_mgr.check_can_trade()
        assert not can_trade
        assert risk_mgr.state.circuit_breaker_active

    def test_backtest_integration(self):
        """Run a backtest as part of E2E validation."""
        from backtesting.simulator import BacktestEngine

        engine = BacktestEngine(StrategyConfig())
        markets = engine.generate_synthetic_markets(n_markets=2000, seed=99)
        result = engine.run(markets, initial_bankroll=10.0)

        assert result.total_trades > 0
        assert 0 <= result.win_rate <= 1
        assert result.max_drawdown_pct >= 0
        assert result.sharpe_ratio is not None
        assert result.profit_factor >= 0
        assert result.final_bankroll > 0
