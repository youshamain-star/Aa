"""
End-to-end test: validates the complete pipeline.

1. Pull/generate markets
2. Generate signals
3. Simulate trades
4. Validate results
"""
import pytest
from datetime import datetime, timezone

from bot.scanner import MarketData
from strategy.market_filter import MarketFilter
from strategy.ev_calculator import EVCalculator
from strategy.bet_sizer import BetSizer
from strategy.risk_manager import RiskManager
from execution.order_executor import OrderExecutor, OrderRequest, OrderSide
from config.settings import StrategyConfig, PolymarketConfig


def _make_test_markets() -> list[MarketData]:
    """Create a set of test markets simulating Polymarket data."""
    return [
        MarketData(
            condition_id="e2e_001",
            question="Will aliens be confirmed by 2026?",
            description="Test long-shot market",
            category="science",
            end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            outcome_yes_token_id="tok_yes_001",
            outcome_no_token_id="tok_no_001",
            probability_yes=0.005,
            probability_no=0.995,
            best_ask_yes=0.005,
            best_bid_yes=0.004,
            best_ask_no=0.996,
            best_bid_no=0.995,
            spread=0.001,
            liquidity_usd=5000.0,
            volume_24h=1200.0,
            is_active=True,
            source_url="test",
        ),
        MarketData(
            condition_id="e2e_002",
            question="Will BTC hit $500k in 2026?",
            description="Crypto long-shot",
            category="crypto",
            end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            outcome_yes_token_id="tok_yes_002",
            outcome_no_token_id="tok_no_002",
            probability_yes=0.008,
            probability_no=0.992,
            best_ask_yes=0.008,
            best_bid_yes=0.007,
            best_ask_no=0.993,
            best_bid_no=0.992,
            spread=0.001,
            liquidity_usd=10000.0,
            volume_24h=3000.0,
            is_active=True,
            source_url="test",
        ),
        MarketData(
            condition_id="e2e_003",
            question="Will a major country adopt UBI?",
            description="Political long-shot",
            category="politics",
            end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            outcome_yes_token_id="tok_yes_003",
            outcome_no_token_id="tok_no_003",
            probability_yes=0.015,
            probability_no=0.985,
            best_ask_yes=0.015,
            best_bid_yes=0.014,
            best_ask_no=0.986,
            best_bid_no=0.985,
            spread=0.001,
            liquidity_usd=3000.0,
            volume_24h=800.0,
            is_active=True,
            source_url="test",
        ),
        MarketData(
            condition_id="e2e_004",
            question="Will the S&P 500 gain 5% this quarter?",
            description="Not a long-shot, should be filtered out",
            category="finance",
            end_date=datetime(2026, 6, 30, tzinfo=timezone.utc),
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
            volume_24h=15000.0,
            is_active=True,
            source_url="test",
        ),
    ]


class TestE2EPipeline:
    """End-to-end pipeline test without external dependencies."""

    def test_full_pipeline(self):
        """
        Complete pipeline:
        1. Markets are provided
        2. Filtered for long-shots
        3. EV calculated with simulated AI signal
        4. Bet sized
        5. Orders executed (dry run)
        6. Risk state updated
        7. Results validated
        """
        config = StrategyConfig()
        markets = _make_test_markets()

        # Step 1: Filter markets
        market_filter = MarketFilter(config)
        opportunities = market_filter.filter_markets(markets)
        assert len(opportunities) > 0, "Should find at least one opportunity"
        assert all(opp.passes for opp in opportunities)
        # e2e_004 (35%) should be filtered out
        opp_ids = [o.market.condition_id for o in opportunities]
        assert "e2e_004" not in opp_ids

        # Step 2: Simulate AI signals (model thinks probability is slightly higher)
        ev_calc = EVCalculator()
        ev_results = []
        for opp in opportunities:
            model_prob = opp.probability * 2.0  # AI thinks 2x more likely
            ev = ev_calc.calculate(
                market_probability=opp.probability,
                model_probability=model_prob,
                cost_per_share=opp.probability,
            )
            ev_results.append((opp, ev))

        # All should have positive EV since model_prob > market_prob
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

            # Step 4: Execute (dry run)
            trades_executed.append({
                "market": opp.market.condition_id,
                "outcome": opp.outcome,
                "cost": bet.recommended_size,
                "ev": ev.expected_value,
                "payout_multiple": opp.payout_multiple,
            })

            risk_mgr.record_trade(opp.market.condition_id, bet.recommended_size)

        assert len(trades_executed) > 0, "Should execute at least one trade"

        # Step 5: Validate risk state
        assert risk_mgr.state.current_bankroll < config.initial_bankroll
        assert risk_mgr.state.daily_exposure > 0
        assert risk_mgr.state.daily_trades > 0

        # Step 6: Validate portfolio-level constraints
        total_cost = sum(t["cost"] for t in trades_executed)
        max_daily = config.initial_bankroll * config.max_daily_exposure_pct
        assert total_cost <= max_daily, "Total cost should not exceed daily limit"

        # Step 7: Validate all EVs are positive
        for trade in trades_executed:
            assert trade["ev"] > 0, f"Trade on {trade['market']} has negative EV"

    def test_pipeline_with_dry_run_executor(self):
        """Test the executor component in dry-run mode."""
        import asyncio

        async def _run():
            executor = OrderExecutor(PolymarketConfig(), dry_run=True)

            order = OrderRequest(
                token_id="test_token_123",
                side=OrderSide.BUY,
                price=0.01,
                size=50.0,
            )

            response = await executor.place_order(order)
            assert response.status == "FILLED"
            assert response.is_dry_run is True
            assert response.filled_size == 50.0
            assert response.avg_price == 0.01

            await executor.close()

        asyncio.run(_run())

    def test_circuit_breaker_in_pipeline(self):
        """Ensure circuit breaker halts trading at 20% loss."""
        config = StrategyConfig()
        risk_mgr = RiskManager(config)

        # Simulate heavy losses
        for i in range(50):
            risk_mgr.record_trade(f"loss_{i}", 5.0)
            risk_mgr.record_resolution(f"loss_{i}", payout=0.0, cost=5.0)

        can_trade, reason = risk_mgr.check_can_trade()
        assert not can_trade
        assert risk_mgr.state.circuit_breaker_active

    def test_backtest_integration(self):
        """Run a backtest as part of E2E validation."""
        from backtesting.simulator import BacktestEngine

        engine = BacktestEngine(StrategyConfig())
        markets = engine.generate_synthetic_markets(n_markets=2000, seed=99)
        result = engine.run(markets, initial_bankroll=1000.0)

        assert result.total_trades > 0
        assert 0 <= result.win_rate <= 1
        assert result.max_drawdown_pct >= 0
        assert result.sharpe_ratio is not None
        assert result.profit_factor >= 0
        assert result.final_bankroll > 0
