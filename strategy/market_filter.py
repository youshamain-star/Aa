"""
Market filter - identifies trending high-volume markets expiring soon.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta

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
    """Filters markets for trending high-volume opportunities expiring soon."""

    def __init__(self, config: StrategyConfig):
        self.config = config

    def filter_markets(self, markets: list[MarketData]) -> list[FilterResult]:
        """
        Screen markets for trending opportunities.

        For each market, checks both YES and NO outcomes for:
        - volume_24h >= min_volume_usd (default $1M)
        - end_date within max_hours_to_expiry (default 24h) and not expired
        - market is active
        """
        results = []

        for market in markets:
            # Check YES outcome
            yes_result = self._evaluate_outcome(market, "yes", market.probability_yes)
            if yes_result.passes:
                results.append(yes_result)

            # Check NO outcome
            no_result = self._evaluate_outcome(market, "no", market.probability_no)
            if no_result.passes:
                results.append(no_result)

        # Sort by volume descending (most trending first)
        results.sort(key=lambda r: r.market.volume_24h, reverse=True)

        logger.info(
            f"Filtered {len(markets)} markets -> {len(results)} trending opportunities"
        )
        return results

    def _evaluate_outcome(
        self, market: MarketData, outcome: str, probability: float
    ) -> FilterResult:
        reasons = []

        # Volume check
        if market.volume_24h < self.config.min_volume_usd:
            reasons.append(
                f"volume ${market.volume_24h:,.0f} < min ${self.config.min_volume_usd:,.0f}"
            )

        # Expiry check
        now = datetime.now(timezone.utc)
        if market.end_date is None:
            reasons.append("no end date")
        else:
            time_to_expiry = market.end_date - now
            max_delta = timedelta(hours=self.config.max_hours_to_expiry)
            if time_to_expiry <= timedelta(0):
                reasons.append("market already expired")
            elif time_to_expiry > max_delta:
                reasons.append(
                    f"expires in {time_to_expiry.total_seconds()/3600:.1f}h > max {self.config.max_hours_to_expiry}h"
                )

        # Must be active
        if not market.is_active:
            reasons.append("market not active")

        payout_multiple = (1.0 / probability) if probability > 0 else 0

        return FilterResult(
            market=market,
            outcome=outcome,
            probability=probability,
            payout_multiple=payout_multiple,
            passes=len(reasons) == 0,
            rejection_reasons=reasons,
        )
