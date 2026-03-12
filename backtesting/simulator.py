"""
Backtesting engine - simulates the trending-bet strategy on synthetic data.

Produces performance metrics: Sharpe ratio, win rate, max drawdown,
profit factor, and ROI.
"""
import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from strategy.ev_calculator import EVCalculator
from strategy.bet_sizer import BetSizer
from strategy.risk_manager import RiskManager
from config.settings import StrategyConfig

logger = logging.getLogger(__name__)


@dataclass
class SimulatedMarket:
    condition_id: str
    question: str
    market_probability: float
    true_probability: float
    liquidity_usd: float
    volume_24h: float = 0.0
    hours_to_expiry: float = 12.0
    resolved: bool = False
    outcome_occurred: bool = False


@dataclass
class SimulatedTrade:
    market_id: str
    cost: float
    shares: float
    price: float
    payout_multiple: float
    ev: float
    outcome_occurred: bool = False
    pnl: float = 0.0


@dataclass
class BacktestResult:
    total_trades: int
    winners: int
    losers: int
    total_cost: float
    total_payout: float
    net_pnl: float
    roi_pct: float
    win_rate: float
    sharpe_ratio: float
    max_drawdown_pct: float
    profit_factor: float
    avg_payout_multiple: float
    final_bankroll: float
    peak_bankroll: float
    daily_returns: list[float] = field(default_factory=list)
    equity_curve: list[float] = field(default_factory=list)


class BacktestEngine:
    """Simulates the trending-bet strategy."""

    def __init__(self, config: Optional[StrategyConfig] = None):
        if config is None:
            config = StrategyConfig()
        self.config = config
        self.ev_calc = EVCalculator()
        self.bet_sizer = BetSizer(config)

    def generate_synthetic_markets(
        self,
        n_markets: int = 5000,
        seed: int = 42,
    ) -> list[SimulatedMarket]:
        """
        Generate synthetic markets for backtesting.

        Creates trending high-volume markets with moderate probabilities
        and short expiry times.
        """
        rng = np.random.default_rng(seed)
        markets = []

        for i in range(n_markets):
            # Market probability centered around 50% (trending markets)
            market_prob = rng.beta(2, 2)
            market_prob = np.clip(market_prob, 0.05, 0.95)

            # True probability with mispricing noise
            noise = rng.normal(0, 0.15)
            true_prob = market_prob + noise
            true_prob = np.clip(true_prob, 0.01, 0.99)

            # High volume (trending markets)
            volume = rng.lognormal(14, 1.0)  # centered ~$1.2M
            liquidity = rng.lognormal(10, 1.5)

            # Short expiry (0-48 hours, most within 24h)
            hours_to_expiry = rng.exponential(12)

            # Resolve based on true probability
            outcome_occurred = rng.random() < true_prob

            markets.append(SimulatedMarket(
                condition_id=f"sim_{i:05d}",
                question=f"Simulated trending event #{i}",
                market_probability=float(market_prob),
                true_probability=float(true_prob),
                liquidity_usd=float(liquidity),
                volume_24h=float(volume),
                hours_to_expiry=float(hours_to_expiry),
                resolved=True,
                outcome_occurred=bool(outcome_occurred),
            ))

        return markets

    def run(
        self,
        markets: list[SimulatedMarket],
        initial_bankroll: float = 10.0,
        use_ai_signal: bool = False,
    ) -> BacktestResult:
        """
        Run the backtest simulation.

        Iterates through markets, applies volume/expiry filters, sizes bets,
        and simulates outcomes.
        """
        risk_mgr = RiskManager(self.config)
        risk_mgr.state.current_bankroll = initial_bankroll
        risk_mgr.state.initial_bankroll = initial_bankroll
        risk_mgr.state.peak_bankroll = initial_bankroll

        trades: list[SimulatedTrade] = []
        equity_curve = [initial_bankroll]
        daily_pnl = []
        batch_pnl = 0.0
        batch_size = 50  # simulate daily batches

        for idx, market in enumerate(markets):
            # Check risk
            can_trade, reason = risk_mgr.check_can_trade()
            if not can_trade:
                logger.info(f"Backtest stopped at market {idx}: {reason}")
                break

            # Filter: volume and expiry
            if market.volume_24h < self.config.min_volume_usd:
                continue

            if market.hours_to_expiry > self.config.max_hours_to_expiry:
                continue

            # Model probability: use true prob with noise (simulates imperfect AI)
            if use_ai_signal:
                model_prob = market.true_probability * np.random.uniform(0.8, 1.2)
                model_prob = np.clip(model_prob, 0.01, 0.99)
            else:
                model_prob = market.market_probability * 1.1  # slight edge assumption

            # EV calculation
            ev_result = self.ev_calc.calculate(
                market_probability=market.market_probability,
                model_probability=model_prob,
                cost_per_share=market.market_probability,
            )

            if not ev_result.is_positive_ev:
                continue

            # Bet sizing
            market_exposure = risk_mgr.check_market_exposure(market.condition_id)
            bet_size = self.bet_sizer.calculate(
                ev_result=ev_result,
                current_bankroll=risk_mgr.state.current_bankroll,
                current_market_exposure=market_exposure,
                current_daily_exposure=risk_mgr.state.daily_exposure,
            )

            if not bet_size.is_allowed or bet_size.recommended_size <= 0:
                continue

            cost = bet_size.recommended_size
            shares = cost / market.market_probability
            payout_multiple = 1.0 / market.market_probability

            # Record trade
            risk_mgr.record_trade(market.condition_id, cost)

            # Resolve
            if market.outcome_occurred:
                payout = shares * 1.0  # $1 per share
                pnl = payout - cost
            else:
                payout = 0.0
                pnl = -cost

            risk_mgr.record_resolution(market.condition_id, payout, cost)

            trade = SimulatedTrade(
                market_id=market.condition_id,
                cost=cost,
                shares=shares,
                price=market.market_probability,
                payout_multiple=payout_multiple,
                ev=ev_result.expected_value,
                outcome_occurred=market.outcome_occurred,
                pnl=pnl,
            )
            trades.append(trade)
            batch_pnl += pnl
            equity_curve.append(risk_mgr.state.current_bankroll)

            # Simulate daily reset
            if (idx + 1) % batch_size == 0:
                daily_pnl.append(batch_pnl)
                batch_pnl = 0.0
                risk_mgr.state.daily_exposure = 0
                risk_mgr.state.daily_trades = 0

        # Final batch
        if batch_pnl != 0:
            daily_pnl.append(batch_pnl)

        return self._compute_results(trades, equity_curve, daily_pnl, initial_bankroll)

    def _compute_results(
        self,
        trades: list[SimulatedTrade],
        equity_curve: list[float],
        daily_returns: list[float],
        initial_bankroll: float,
    ) -> BacktestResult:
        """Compute all performance metrics."""
        if not trades:
            return BacktestResult(
                total_trades=0, winners=0, losers=0,
                total_cost=0, total_payout=0, net_pnl=0,
                roi_pct=0, win_rate=0, sharpe_ratio=0,
                max_drawdown_pct=0, profit_factor=0,
                avg_payout_multiple=0, final_bankroll=initial_bankroll,
                peak_bankroll=initial_bankroll,
                daily_returns=[], equity_curve=[initial_bankroll],
            )

        winners = [t for t in trades if t.pnl > 0]
        losers = [t for t in trades if t.pnl <= 0]
        total_cost = sum(t.cost for t in trades)
        total_payout = sum(t.pnl + t.cost for t in trades if t.pnl > 0)
        net_pnl = sum(t.pnl for t in trades)
        final_bankroll = equity_curve[-1]

        # Win rate
        win_rate = len(winners) / len(trades) if trades else 0

        # ROI
        roi_pct = (net_pnl / initial_bankroll) * 100 if initial_bankroll > 0 else 0

        # Sharpe ratio (annualized, assuming daily returns)
        if daily_returns and len(daily_returns) > 1:
            dr = np.array(daily_returns)
            sharpe = (dr.mean() / dr.std()) * np.sqrt(252) if dr.std() > 0 else 0
        else:
            sharpe = 0

        # Max drawdown
        peak = equity_curve[0]
        max_dd = 0
        for val in equity_curve:
            if val > peak:
                peak = val
            dd = (peak - val) / peak if peak > 0 else 0
            max_dd = max(max_dd, dd)

        # Profit factor
        gross_profit = sum(t.pnl for t in winners)
        gross_loss = abs(sum(t.pnl for t in losers))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

        # Average payout multiple
        avg_multiple = np.mean([t.payout_multiple for t in trades])

        peak_bankroll = max(equity_curve)

        return BacktestResult(
            total_trades=len(trades),
            winners=len(winners),
            losers=len(losers),
            total_cost=total_cost,
            total_payout=total_payout,
            net_pnl=net_pnl,
            roi_pct=roi_pct,
            win_rate=win_rate,
            sharpe_ratio=float(sharpe),
            max_drawdown_pct=max_dd * 100,
            profit_factor=profit_factor,
            avg_payout_multiple=float(avg_multiple),
            final_bankroll=final_bankroll,
            peak_bankroll=peak_bankroll,
            daily_returns=daily_returns,
            equity_curve=equity_curve,
        )

    def print_report(self, result: BacktestResult):
        """Print a formatted backtest report."""
        print("\n" + "=" * 60)
        print("          BACKTEST RESULTS")
        print("=" * 60)
        print(f"  Total Trades:        {result.total_trades}")
        print(f"  Winners:             {result.winners}")
        print(f"  Losers:              {result.losers}")
        print(f"  Win Rate:            {result.win_rate:.2%}")
        print(f"  Avg Payout Multiple: {result.avg_payout_multiple:.1f}x")
        print("-" * 60)
        print(f"  Total Cost:          ${result.total_cost:.2f}")
        print(f"  Total Payout:        ${result.total_payout:.2f}")
        print(f"  Net PnL:             ${result.net_pnl:.2f}")
        print(f"  ROI:                 {result.roi_pct:.2f}%")
        print("-" * 60)
        print(f"  Sharpe Ratio:        {result.sharpe_ratio:.3f}")
        print(f"  Max Drawdown:        {result.max_drawdown_pct:.2f}%")
        print(f"  Profit Factor:       {result.profit_factor:.3f}")
        print("-" * 60)
        print(f"  Initial Bankroll:    ${result.equity_curve[0]:.2f}")
        print(f"  Final Bankroll:      ${result.final_bankroll:.2f}")
        print(f"  Peak Bankroll:       ${result.peak_bankroll:.2f}")
        print("=" * 60 + "\n")
