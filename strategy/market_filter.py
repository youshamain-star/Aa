"""
Market filter - identifies markets matching the long-shot micro-bet criteria.
"""
import logging
from dataclasses import dataclass

from bot.scanner import MarketData
from config.settings import StrategyConfig

logger = logging.getLogger(__name__)


@dataclass
class FilterResult:
    market: MarketData
    outcome: str  # "yes" or "no"
    probability: float
    payout_multiple: float
    passes: bool
    rejection_reasons: list[str]


class MarketFilter:
    """Filters markets for long-shot micro-bet opportunities."""

    def __init__(self, config: StrategyConfig):
        self.config = config

    def filter_markets(self, markets: list[MarketData]) -> list[FilterResult]:
        """
        Screen markets for long-shot opportunities.

        For each market, checks both YES and NO outcomes for:
        - probability < max_probability (default 2%)
        - payout_multiple > min_payout_multiple (default 50x)
        - liquidity > min_liquidity_usd
        """
        results = []

        for market in markets:
            # Check YES outcome as a long shot
            yes_result = self._evaluate_outcome(market, "yes", market.probability_yes)
            if yes_result.passes:
                results.append(yes_result)

            # Check NO outcome as a long shot
            no_result = self._evaluate_outcome(market, "no", market.probability_no)
            if no_result.passes:
                results.append(no_result)

        logger.info(
            f"Filtered {len(markets)} markets -> {len(results)} qualifying opportunities"
        )
        return results

    def _evaluate_outcome(
        self, market: MarketData, outcome: str, probability: float
    ) -> FilterResult:
        reasons = []

        # Probability check
        if probability > self.config.max_probability:
            reasons.append(
                f"probability {probability:.4f} > max {self.config.max_probability}"
            )

        # Payout multiple
        payout_multiple = (1.0 / probability) if probability > 0 else 0
        if payout_multiple < self.config.min_payout_multiple:
            reasons.append(
                f"payout {payout_multiple:.1f}x < min {self.config.min_payout_multiple}x"
            )

        # Liquidity
        if market.liquidity_usd < self.config.min_liquidity_usd:
            reasons.append(
                f"liquidity ${market.liquidity_usd:.0f} < min ${self.config.min_liquidity_usd:.0f}"
            )

        # Must be active
        if not market.is_active:
            reasons.append("market not active")

        return FilterResult(
            market=market,
            outcome=outcome,
            probability=probability,
            payout_multiple=payout_multiple,
            passes=len(reasons) == 0,
            rejection_reasons=reasons,
        )
