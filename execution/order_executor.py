"""
Order execution engine for Polymarket CLOB.

Handles order placement, tracking, and cancellation.
Supports both live and dry-run modes.
"""
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

import httpx

from config.settings import PolymarketConfig

logger = logging.getLogger(__name__)


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(Enum):
    LIMIT = "LMT"
    MARKET = "MKT"


@dataclass
class OrderRequest:
    token_id: str
    side: OrderSide
    price: float
    size: float  # number of shares
    order_type: OrderType = OrderType.LIMIT
    expiration: int = 0  # 0 = GTC


@dataclass
class OrderResponse:
    order_id: str
    status: str
    filled_size: float
    avg_price: float
    timestamp: datetime
    is_dry_run: bool
    raw_response: dict


class OrderExecutor:
    """Executes orders on Polymarket's CLOB."""

    def __init__(self, config: PolymarketConfig, dry_run: bool = True):
        self.config = config
        self.dry_run = dry_run
        self._client = httpx.AsyncClient(timeout=30.0)
        self._order_count = 0

    async def close(self):
        await self._client.aclose()

    async def place_order(self, request: OrderRequest) -> OrderResponse:
        """Place an order on the CLOB (or simulate in dry-run mode)."""
        if self.dry_run:
            return self._simulate_order(request)

        return await self._execute_live_order(request)

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel an open order."""
        if self.dry_run:
            logger.info(f"[DRY RUN] Cancelled order {order_id}")
            return True

        try:
            resp = await self._client.delete(
                f"{self.config.api_base_url}/order/{order_id}",
                headers=self._build_headers("DELETE", f"/order/{order_id}"),
            )
            resp.raise_for_status()
            return True
        except httpx.HTTPError as e:
            logger.error(f"Failed to cancel order {order_id}: {e}")
            return False

    async def get_open_orders(self) -> list[dict]:
        """Get all open orders."""
        if self.dry_run:
            return []

        try:
            resp = await self._client.get(
                f"{self.config.api_base_url}/orders",
                headers=self._build_headers("GET", "/orders"),
            )
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch open orders: {e}")
            return []

    def _simulate_order(self, request: OrderRequest) -> OrderResponse:
        """Simulate order execution for dry-run mode."""
        self._order_count += 1
        order_id = f"dry_run_{self._order_count}_{int(time.time())}"

        logger.info(
            f"[DRY RUN] Order placed: {request.side.value} {request.size:.4f} shares "
            f"of {request.token_id[:16]}... @ ${request.price:.4f}"
        )

        return OrderResponse(
            order_id=order_id,
            status="FILLED",
            filled_size=request.size,
            avg_price=request.price,
            timestamp=datetime.now(timezone.utc),
            is_dry_run=True,
            raw_response={"simulated": True},
        )

    async def _execute_live_order(self, request: OrderRequest) -> OrderResponse:
        """Execute a real order on Polymarket CLOB."""
        payload = {
            "tokenID": request.token_id,
            "side": request.side.value,
            "price": str(request.price),
            "size": str(request.size),
            "type": request.order_type.value,
            "feeRateBps": "0",
            "nonce": str(int(time.time() * 1000)),
        }

        if request.expiration > 0:
            payload["expiration"] = str(request.expiration)

        try:
            headers = self._build_headers("POST", "/order", json.dumps(payload))
            resp = await self._client.post(
                f"{self.config.api_base_url}/order",
                json=payload,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

            return OrderResponse(
                order_id=data.get("orderID", ""),
                status=data.get("status", "UNKNOWN"),
                filled_size=float(data.get("filledSize", 0)),
                avg_price=float(data.get("avgPrice", request.price)),
                timestamp=datetime.now(timezone.utc),
                is_dry_run=False,
                raw_response=data,
            )
        except httpx.HTTPError as e:
            logger.error(f"Order execution failed: {e}")
            return OrderResponse(
                order_id="",
                status="FAILED",
                filled_size=0,
                avg_price=0,
                timestamp=datetime.now(timezone.utc),
                is_dry_run=False,
                raw_response={"error": str(e)},
            )

    def _build_headers(
        self, method: str, path: str, body: str = ""
    ) -> dict[str, str]:
        """Build authenticated request headers for Polymarket CLOB API."""
        timestamp = str(int(time.time()))
        message = f"{timestamp}{method}{path}{body}"

        if self.config.api_secret:
            signature = hmac.new(
                self.config.api_secret.encode(),
                message.encode(),
                hashlib.sha256,
            ).hexdigest()
        else:
            signature = ""

        return {
            "POLY-API-KEY": self.config.api_key,
            "POLY-SIGNATURE": signature,
            "POLY-TIMESTAMP": timestamp,
            "POLY-PASSPHRASE": self.config.api_passphrase,
            "Content-Type": "application/json",
        }
