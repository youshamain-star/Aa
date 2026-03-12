"""
Expected Value calculator for prediction market bets.

EV = (model_probability * payout) - cost

A bet is only placed when EV > 0, meaning we believe the market
underprices the true probability of the event.
"""
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class EVResult:
    market_probability: float
    model_probability: float
    cost: float          # price per share (what you pay)
    payout: float        # payout per share if event occurs ($1.00 on Polymarket)
    expected_value: float
    payout_multiple: float
    edge: float          # model_prob - market_prob
    is_positive_ev: bool
    kelly_fraction: float


class EVCalculator:
    """Calculates expected value and edge for prediction market bets."""

    PAYOUT_PER_SHARE = 1.0  # Polymarket pays $1 per winning share

    def calculate(
        self,
        market_probability: float,
        model_probability: float,
        cost_per_share: float | None = None,
    ) -> EVResult:
        """
        Calculate the expected value of a binary outcome bet.

        Args:
            market_probability: The implied probability from market price.
            model_probability: Our model's estimated true probability.
            cost_per_share: Price to buy one share. Defaults to market_probability.

        Returns:
            EVResult with all computed metrics.
        """
        if cost_per_share is None:
            cost_per_share = market_probability

        cost_per_share = max(cost_per_share, 0.001)  # avoid division by zero

        payout = self.PAYOUT_PER_SHARE
        ev = (model_probability * payout) - cost_per_share
        payout_multiple = payout / cost_per_share
        edge = model_probability - market_probability

        # Kelly criterion: f* = (bp - q) / b
        # b = net payout ratio (payout/cost - 1), p = win prob, q = 1-p
        b = (payout / cost_per_share) - 1
        if b > 0:
            kelly = (b * model_probability - (1 - model_probability)) / b
            kelly = max(kelly, 0.0)
        else:
            kelly = 0.0

        return EVResult(
            market_probability=market_probability,
            model_probability=model_probability,
            cost=cost_per_share,
            payout=payout,
            expected_value=ev,
            payout_multiple=payout_multiple,
            edge=edge,
            is_positive_ev=ev > 0,
            kelly_fraction=kelly,
        )

    def calculate_portfolio_ev(self, results: list[EVResult]) -> dict:
        """Aggregate EV metrics across a portfolio of bets."""
        if not results:
            return {"total_ev": 0, "avg_edge": 0, "positive_ev_count": 0}

        total_ev = sum(r.expected_value for r in results)
        avg_edge = sum(r.edge for r in results) / len(results)
        pos_ev = sum(1 for r in results if r.is_positive_ev)

        return {
            "total_ev": total_ev,
            "avg_edge": avg_edge,
            "positive_ev_count": pos_ev,
            "total_bets": len(results),
            "pct_positive": pos_ev / len(results),
        }
