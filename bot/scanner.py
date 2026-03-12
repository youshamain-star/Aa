"""
Market scanner - fetches and filters markets from Polymarket.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import httpx

from config.settings import AppConfig

logger = logging.getLogger(__name__)


@dataclass
class MarketData:
    condition_id: str
    question: str
    description: str
    category: str
    end_date: Optional[datetime]
    outcome_yes_token_id: str
    outcome_no_token_id: str
    probability_yes: float
    probability_no: float
    best_ask_yes: float
    best_bid_yes: float
    best_ask_no: float
    best_bid_no: float
    spread: float
    liquidity_usd: float
    volume_24h: float
    is_active: bool
    source_url: str


class MarketScanner:
    """Scans Polymarket for active markets and extracts pricing data."""

    def __init__(self, config: AppConfig):
        self.config = config
        self.gamma_url = config.polymarket.gamma_url
        self.clob_url = config.polymarket.api_base_url
        self._client = httpx.AsyncClient(timeout=30.0)

    async def close(self):
        await self._client.aclose()

    async def fetch_active_markets(self, limit: int = 500) -> list[MarketData]:
        """Fetch all active markets from Polymarket's Gamma API."""
        markets = []
        offset = 0
        page_size = min(limit, 100)

        while len(markets) < limit:
            try:
                resp = await self._client.get(
                    f"{self.gamma_url}/markets",
                    params={
                        "limit": page_size,
                        "offset": offset,
                        "active": True,
                        "closed": False,
                    },
                )
                resp.raise_for_status()
                data = resp.json()

                if not data:
                    break

                for m in data:
                    parsed = self._parse_market(m)
                    if parsed:
                        markets.append(parsed)

                offset += page_size
                if len(data) < page_size:
                    break

            except httpx.HTTPError as e:
                logger.error(f"Error fetching markets at offset {offset}: {e}")
                break

        logger.info(f"Fetched {len(markets)} active markets")
        return markets[:limit]

    async def fetch_orderbook(self, token_id: str) -> dict:
        """Fetch the order book for a specific token."""
        try:
            resp = await self._client.get(
                f"{self.clob_url}/book",
                params={"token_id": token_id},
            )
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as e:
            logger.error(f"Error fetching orderbook for {token_id}: {e}")
            return {"bids": [], "asks": []}

    async def fetch_market_price(self, token_id: str) -> Optional[float]:
        """Get the current mid-market price for a token."""
        try:
            resp = await self._client.get(
                f"{self.clob_url}/price",
                params={"token_id": token_id, "side": "buy"},
            )
            resp.raise_for_status()
            data = resp.json()
            return float(data.get("price", 0))
        except (httpx.HTTPError, ValueError) as e:
            logger.error(f"Error fetching price for {token_id}: {e}")
            return None

    def _parse_market(self, raw: dict) -> Optional[MarketData]:
        """Parse raw API response into MarketData."""
        try:
            tokens = raw.get("tokens", [])
            if len(tokens) >= 2:
                yes_token = tokens[0].get("token_id", "")
                no_token = tokens[1].get("token_id", "")
                prob_yes = float(tokens[0].get("price", 0.5))
                prob_no = float(tokens[1].get("price", 0.5))
            else:
                # Parse clobTokenIds (can be string or list)
                clob_tokens = raw.get("clobTokenIds", "")
                if isinstance(clob_tokens, str):
                    # Handle JSON array string like '["id1","id2"]' or comma-separated
                    import json as _json
                    try:
                        token_ids = _json.loads(clob_tokens) if clob_tokens.startswith("[") else [t.strip().strip('"') for t in clob_tokens.split(",") if t.strip()]
                    except (ValueError, TypeError):
                        token_ids = [t.strip().strip('"') for t in clob_tokens.split(",") if t.strip()]
                elif isinstance(clob_tokens, list):
                    token_ids = clob_tokens
                else:
                    return None
                if len(token_ids) < 2:
                    return None
                yes_token = token_ids[0]
                no_token = token_ids[1]

                # Parse outcomePrices (can be JSON array string or comma-separated)
                outcome_prices = raw.get("outcomePrices", "")
                if isinstance(outcome_prices, list):
                    prices = [float(p) for p in outcome_prices]
                elif isinstance(outcome_prices, str) and outcome_prices:
                    import json as _json
                    try:
                        prices = [float(p) for p in _json.loads(outcome_prices)]
                    except (ValueError, TypeError):
                        prices = [float(p) for p in outcome_prices.split(",")]
                else:
                    prices = [0.5, 0.5]
                prob_yes = prices[0] if len(prices) > 0 else 0.5
                prob_no = prices[1] if len(prices) > 1 else (1 - prob_yes)

            end_date_str = raw.get("endDate") or raw.get("end_date_iso")
            end_date = None
            if end_date_str:
                try:
                    end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    pass

            liquidity = float(raw.get("liquidityNum", 0) or raw.get("liquidity", 0) or 0)
            volume = float(raw.get("volume24hr", 0) or raw.get("volume24hrClob", 0) or raw.get("volumeNum", 0) or 0)
            spread = float(raw.get("spread", 0) or 0)

            # Best bid/ask from outcomes
            best_ask_yes = float(raw.get("bestAsk", prob_yes) or prob_yes)
            best_bid_yes = float(raw.get("bestBid", prob_yes) or prob_yes)

            return MarketData(
                condition_id=raw.get("conditionId") or raw.get("condition_id", ""),
                question=raw.get("question", ""),
                description=raw.get("description", ""),
                category=raw.get("groupItemTitle") or raw.get("category", ""),
                end_date=end_date,
                outcome_yes_token_id=yes_token,
                outcome_no_token_id=no_token,
                probability_yes=prob_yes,
                probability_no=prob_no,
                best_ask_yes=best_ask_yes,
                best_bid_yes=best_bid_yes,
                best_ask_no=1 - best_bid_yes if best_bid_yes else prob_no,
                best_bid_no=1 - best_ask_yes if best_ask_yes else prob_no,
                spread=spread,
                liquidity_usd=liquidity,
                volume_24h=volume,
                is_active=True,
                source_url=raw.get("marketSlug", ""),
            )
        except (KeyError, ValueError, TypeError) as e:
            logger.debug(f"Failed to parse market: {e}")
            return None
