#!/usr/bin/env python3
"""Standalone backtest runner script."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backtesting.simulator import BacktestEngine
from config.settings import StrategyConfig


def main():
    config = StrategyConfig()
    engine = BacktestEngine(config)

    print("=" * 60)
    print("  Polymarket Micro-Bet Strategy Backtest")
    print("=" * 60)
    print(f"\n  Configuration:")
    print(f"    Initial bankroll:    ${config.initial_bankroll:.2f}")
    print(f"    Max probability:     {config.max_probability:.2%}")
    print(f"    Min payout multiple: {config.min_payout_multiple:.0f}x")
    print(f"    Bet range:           ${config.min_bet_size:.2f} - ${config.max_bet_size:.2f}")
    print(f"    Max market exposure:  {config.max_exposure_per_market_pct:.2%}")
    print(f"    Max daily exposure:  {config.max_daily_exposure_pct:.2%}")
    print(f"    Circuit breaker:     {config.circuit_breaker_loss_pct:.2%} loss")

    # Generate markets
    n_markets = 10000
    print(f"\n  Generating {n_markets:,} synthetic markets...")
    markets = engine.generate_synthetic_markets(n_markets=n_markets, seed=42)

    qualifying = sum(
        1 for m in markets
        if m.market_probability <= config.max_probability
        and (1 / m.market_probability) >= config.min_payout_multiple
        and m.liquidity_usd >= config.min_liquidity_usd
    )
    print(f"  Markets qualifying filter: {qualifying}")

    # Run without AI
    print("\n  --- Backtest: Naive Edge (no AI) ---")
    result1 = engine.run(markets, initial_bankroll=1000.0, use_ai_signal=False)
    engine.print_report(result1)

    # Run with simulated AI
    print("  --- Backtest: With Simulated AI Signals ---")
    result2 = engine.run(markets, initial_bankroll=1000.0, use_ai_signal=True)
    engine.print_report(result2)


if __name__ == "__main__":
    main()
