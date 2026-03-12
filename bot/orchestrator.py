"""
Trading bot orchestrator - the main loop that ties all components together.

1. Scans markets every N minutes
2. Filters for long-shot opportunities
3. Generates AI signals
4. Calculates EV and bet sizes
5. Executes trades
6. Logs everything
"""
import asyncio
import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import select

from ai_engine.signal_generator import AISignalEngine
from bot.scanner import MarketScanner, MarketData
from config.settings import AppConfig
from database.engine import get_session
from database.models import Market, Trade, Signal, TradeStatus, TradeDirection, SignalType
from execution.order_executor import OrderExecutor, OrderRequest, OrderSide
from monitoring.dashboard import log_trade, log_activity, log_cycle
from strategy.bet_sizer import BetSizer
from strategy.ev_calculator import EVCalculator
from strategy.market_filter import MarketFilter
from strategy.risk_manager import RiskManager

logger = logging.getLogger(__name__)


class TradingBot:
    """Main trading bot orchestrator."""

    def __init__(self, config: AppConfig):
        self.config = config
        self.scanner = MarketScanner(config)
        self.market_filter = MarketFilter(config.strategy)
        self.ev_calculator = EVCalculator()
        self.bet_sizer = BetSizer(config.strategy)
        self.risk_manager = RiskManager(config.strategy)
        self.executor = OrderExecutor(config.polymarket, dry_run=config.bot.dry_run)
        self.ai_engine = AISignalEngine(config.ai)
        self._running = False
        self._cycle_count = 0

    async def start(self):
        """Start the trading bot main loop."""
        self._running = True
        logger.info(
            f"Trading bot starting | Bankroll: ${self.config.strategy.initial_bankroll} | "
            f"Dry run: {self.config.bot.dry_run} | "
            f"Scan interval: {self.config.bot.scan_interval_seconds}s"
        )

        while self._running:
            try:
                await self.run_cycle()
            except Exception as e:
                logger.error(f"Error in trading cycle: {e}", exc_info=True)

            await asyncio.sleep(self.config.bot.scan_interval_seconds)

    async def stop(self):
        """Stop the trading bot."""
        self._running = False
        await self.scanner.close()
        await self.executor.close()
        await self.ai_engine.close()
        logger.info("Trading bot stopped")

    async def run_cycle(self) -> list[Trade]:
        """Run one complete scan-evaluate-trade cycle."""
        self._cycle_count += 1
        cycle_start = datetime.now(timezone.utc)
        logger.info(f"=== Cycle {self._cycle_count} started at {cycle_start.isoformat()} ===")

        # 1. Check risk controls
        can_trade, reason = self.risk_manager.check_can_trade()
        if not can_trade:
            logger.warning(f"Trading blocked: {reason}")
            return []

        # 2. Scan markets
        log_activity(f"Cycle {self._cycle_count}: Scanning markets...")
        markets = await self.scanner.fetch_active_markets(limit=500)
        if not markets:
            logger.warning("No markets fetched")
            log_activity("No markets fetched from Polymarket", "warning")
            return []
        log_activity(f"Fetched {len(markets)} active markets")

        # 3. Filter for long-shot opportunities
        opportunities = self.market_filter.filter_markets(markets)
        if not opportunities:
            logger.info("No qualifying opportunities found")
            log_activity("No trending opportunities this cycle")
            log_cycle(0)
            return []
        log_activity(f"Found {len(opportunities)} trending opportunities")

        # 4. Generate AI signals for top opportunities
        opp_markets = [opp.market for opp in opportunities[:20]]
        signals = await self.ai_engine.generate_signals_batch(opp_markets, max_signals=10)
        signal_map = {s.condition_id: s for s in signals}

        # 5. Evaluate EV and place trades
        trades_placed = []
        for opp in opportunities:
            # Re-check risk before each trade
            can_trade, reason = self.risk_manager.check_can_trade()
            if not can_trade:
                logger.info(f"Stopping trades: {reason}")
                break

            # Get model probability from AI signal or use market prob with small edge
            signal = signal_map.get(opp.market.condition_id)
            if signal:
                model_prob = signal.model_probability
            else:
                # Without AI signal, use a conservative estimate
                model_prob = opp.probability * 1.1  # assume slight mispricing

            # Calculate EV
            ev_result = self.ev_calculator.calculate(
                market_probability=opp.probability,
                model_probability=model_prob,
                cost_per_share=opp.probability,
            )

            if not ev_result.is_positive_ev:
                continue

            if ev_result.expected_value < self.config.strategy.min_ev_threshold:
                continue

            # Calculate bet size
            market_exposure = self.risk_manager.check_market_exposure(opp.market.condition_id)
            bet_size = self.bet_sizer.calculate(
                ev_result=ev_result,
                current_bankroll=self.risk_manager.state.current_bankroll,
                current_market_exposure=market_exposure,
                current_daily_exposure=self.risk_manager.state.daily_exposure,
            )

            if not bet_size.is_allowed:
                continue

            # Calculate shares to buy
            shares = bet_size.recommended_size / opp.probability

            # Select token ID
            token_id = (
                opp.market.outcome_yes_token_id
                if opp.outcome == "yes"
                else opp.market.outcome_no_token_id
            )

            # Execute order
            order = OrderRequest(
                token_id=token_id,
                side=OrderSide.BUY,
                price=opp.probability,
                size=round(shares, 4),
            )

            response = await self.executor.place_order(order)

            if response.status in ("FILLED", "PARTIALLY_FILLED"):
                # Record in risk manager
                self.risk_manager.record_trade(opp.market.condition_id, bet_size.recommended_size)

                # Persist to database
                trade = await self._save_trade(opp, ev_result, bet_size, response, signal)
                if trade:
                    trades_placed.append(trade)

                log_trade({
                    "time": datetime.now(timezone.utc).strftime("%H:%M:%S"),
                    "question": opp.market.question[:80] if opp.market.question else "",
                    "condition_id": opp.market.condition_id,
                    "outcome": opp.outcome,
                    "cost": round(bet_size.recommended_size, 2),
                    "payout_multiple": round(opp.payout_multiple, 1),
                    "ev": round(ev_result.expected_value, 4),
                    "model_prob": round(model_prob, 4),
                    "market_prob": round(opp.probability, 4),
                })
                log_activity(
                    f"TRADE: {opp.outcome.upper()} ${bet_size.recommended_size:.2f} @ "
                    f"{opp.probability:.4f} | {opp.payout_multiple:.0f}x | "
                    f"EV:{ev_result.expected_value:+.4f}"
                )

                logger.info(
                    f"TRADE: {opp.outcome.upper()} on '{opp.market.question[:60]}' | "
                    f"${bet_size.recommended_size:.2f} @ {opp.probability:.4f} | "
                    f"EV: {ev_result.expected_value:.4f} | "
                    f"Payout: {opp.payout_multiple:.0f}x"
                )

        elapsed = (datetime.now(timezone.utc) - cycle_start).total_seconds()
        log_cycle(len(opportunities))
        log_activity(
            f"Cycle {self._cycle_count} done: {len(trades_placed)} trades in {elapsed:.1f}s | "
            f"Bankroll: ${self.risk_manager.state.current_bankroll:.2f}"
        )
        logger.info(
            f"=== Cycle {self._cycle_count} complete: "
            f"{len(trades_placed)} trades in {elapsed:.1f}s | "
            f"Bankroll: ${self.risk_manager.state.current_bankroll:.2f} ==="
        )
        return trades_placed

    async def _save_trade(self, opp, ev_result, bet_size, response, signal) -> Optional[Trade]:
        """Persist trade and related data to database."""
        try:
            async with get_session() as session:
                # Upsert market
                result = await session.execute(
                    select(Market).where(Market.condition_id == opp.market.condition_id)
                )
                db_market = result.scalar_one_or_none()

                if not db_market:
                    db_market = Market(
                        condition_id=opp.market.condition_id,
                        question=opp.market.question,
                        description=opp.market.description[:1000] if opp.market.description else None,
                        category=opp.market.category,
                        end_date=opp.market.end_date,
                        outcome_yes_token_id=opp.market.outcome_yes_token_id,
                        outcome_no_token_id=opp.market.outcome_no_token_id,
                        probability_yes=opp.market.probability_yes,
                        probability_no=opp.market.probability_no,
                        liquidity_usd=opp.market.liquidity_usd,
                        volume_24h=opp.market.volume_24h,
                    )
                    session.add(db_market)
                    await session.flush()

                # Save trade
                trade = Trade(
                    market_id=db_market.id,
                    condition_id=opp.market.condition_id,
                    direction=TradeDirection.BUY,
                    outcome=opp.outcome,
                    price=Decimal(str(opp.probability)),
                    size=Decimal(str(response.filled_size)),
                    cost=Decimal(str(bet_size.recommended_size)),
                    potential_payout=Decimal(str(response.filled_size)),  # $1 per share
                    expected_value=Decimal(str(round(ev_result.expected_value, 8))),
                    order_id=response.order_id,
                    status=TradeStatus.FILLED if response.status == "FILLED" else TradeStatus.PARTIALLY_FILLED,
                    fill_price=Decimal(str(response.avg_price)),
                    fill_size=Decimal(str(response.filled_size)),
                    bankroll_at_trade=Decimal(str(self.risk_manager.state.current_bankroll)),
                    bet_pct_of_bankroll=Decimal(str(
                        bet_size.recommended_size / self.risk_manager.state.current_bankroll
                    )),
                    daily_exposure_at_trade=Decimal(str(self.risk_manager.state.daily_exposure)),
                    executed_at=response.timestamp,
                    is_dry_run=response.is_dry_run,
                )
                session.add(trade)

                # Save signal if available
                if signal:
                    db_signal = Signal(
                        market_id=db_market.id,
                        signal_type=SignalType.AI_ANALYSIS,
                        model_probability=signal.model_probability,
                        market_probability=signal.market_probability,
                        probability_delta=signal.model_probability - signal.market_probability,
                        confidence=signal.confidence,
                        reasoning=signal.reasoning,
                        source="ai_engine",
                    )
                    session.add(db_signal)

                return trade

        except Exception as e:
            logger.error(f"Failed to save trade: {e}", exc_info=True)
            return None
