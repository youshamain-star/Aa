"""
Bet sizing module.

Determines the optimal bet size based on:
- Kelly criterion (fractional)
- Fixed micro-bet constraints
- Risk limits
"""
import logging
from dataclasses import dataclass

from config.settings import StrategyConfig
from strategy.ev_calculator import EVResult

logger = logging.getLogger(__name__)


@dataclass
class BetSize:
    recommended_size: float
    kelly_size: float
    capped_size: float
    reason: str
    is_allowed: bool


class BetSizer:
    """Determines bet size within risk constraints."""

    KELLY_FRACTION = 0.25  # Use quarter-Kelly for safety

    def __init__(self, config: StrategyConfig):
        self.config = config

    def calculate(
        self,
        ev_result: EVResult,
        current_bankroll: float,
        current_market_exposure: float = 0.0,
        current_daily_exposure: float = 0.0,
    ) -> BetSize:
        """
        Calculate the bet size for a given opportunity.

        Returns a BetSize with the recommended amount in USD.
        """
        # Kelly-optimal size
        kelly_size = ev_result.kelly_fraction * self.KELLY_FRACTION * current_bankroll

        # Clamp to min/max bet range
        if kelly_size < self.config.min_bet_size:
            capped = self.config.min_bet_size if ev_result.is_positive_ev else 0.0
        else:
            capped = min(kelly_size, self.config.max_bet_size)

        # Check per-market exposure limit
        max_market_exposure = current_bankroll * self.config.max_exposure_per_market_pct
        remaining_market = max_market_exposure - current_market_exposure
        if remaining_market <= 0:
            return BetSize(
                recommended_size=0,
                kelly_size=kelly_size,
                capped_size=capped,
                reason=f"Market exposure limit reached ({current_market_exposure:.2f}/{max_market_exposure:.2f})",
                is_allowed=False,
            )
        capped = min(capped, remaining_market)

        # Check daily exposure limit
        max_daily = current_bankroll * self.config.max_daily_exposure_pct
        remaining_daily = max_daily - current_daily_exposure
        if remaining_daily <= 0:
            return BetSize(
                recommended_size=0,
                kelly_size=kelly_size,
                capped_size=capped,
                reason=f"Daily exposure limit reached ({current_daily_exposure:.2f}/{max_daily:.2f})",
                is_allowed=False,
            )
        capped = min(capped, remaining_daily)

        # Final size must be at least min_bet_size
        if capped < self.config.min_bet_size:
            return BetSize(
                recommended_size=0,
                kelly_size=kelly_size,
                capped_size=capped,
                reason="Capped size below minimum bet",
                is_allowed=False,
            )

        return BetSize(
            recommended_size=round(capped, 2),
            kelly_size=round(kelly_size, 4),
            capped_size=round(capped, 2),
            reason="Within all limits",
            is_allowed=True,
        )
