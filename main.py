"""
Main entry point for the Polymarket Trading Bot.

Usage:
    python main.py              # Run the bot (default: dry run)
    python main.py --live       # Run in live mode (real trades)
    python main.py --backtest   # Run backtest simulation
    python main.py --dashboard  # Start monitoring dashboard only
"""
import argparse
import asyncio
import logging
import signal
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv
load_dotenv()

import uvicorn

from config.settings import get_config
from bot.orchestrator import TradingBot
from monitoring.dashboard import app as dashboard_app, set_risk_manager, set_start_time


def setup_logging(level: str = "INFO"):
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s | %(levelname)-8s | %(name)-30s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("trading_bot.log"),
        ],
    )


async def run_bot(live: bool = False):
    """Run the trading bot."""
    config = get_config()

    # Override dry_run based on CLI flag
    if live:
        import os
        os.environ["DRY_RUN"] = "false"
        config = get_config()
        logging.warning("LIVE TRADING MODE - Real money at risk!")

    bot = TradingBot(config)
    set_risk_manager(bot.risk_manager)
    set_start_time(datetime.now(timezone.utc))

    # Handle graceful shutdown
    loop = asyncio.get_event_loop()
    stop_event = asyncio.Event()

    def _shutdown():
        logging.info("Shutdown signal received")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _shutdown)
        except NotImplementedError:
            # Windows doesn't support add_signal_handler
            pass

    # Start dashboard in background
    dashboard_config = uvicorn.Config(dashboard_app, host="0.0.0.0", port=8888, log_level="warning")
    dashboard_server = uvicorn.Server(dashboard_config)
    dashboard_task = asyncio.create_task(dashboard_server.serve())

    logging.info("Dashboard available at http://localhost:8888")

    # Run bot until stop signal
    try:
        bot_task = asyncio.create_task(bot.start())
        await stop_event.wait()
    except KeyboardInterrupt:
        pass
    finally:
        await bot.stop()
        dashboard_server.should_exit = True
        await dashboard_task


def run_backtest():
    """Run the backtesting simulation."""
    from backtesting.simulator import BacktestEngine
    from config.settings import StrategyConfig

    config = StrategyConfig()
    engine = BacktestEngine(config)

    print("Generating synthetic markets...")
    markets = engine.generate_synthetic_markets(n_markets=10000, seed=42)

    print("Running backtest without AI signals...")
    result_no_ai = engine.run(markets, initial_bankroll=1000.0, use_ai_signal=False)
    engine.print_report(result_no_ai)

    print("Running backtest with simulated AI signals...")
    result_ai = engine.run(markets, initial_bankroll=1000.0, use_ai_signal=True)
    engine.print_report(result_ai)


def run_dashboard():
    """Start the monitoring dashboard standalone."""
    uvicorn.run(dashboard_app, host="0.0.0.0", port=8888)


def main():
    parser = argparse.ArgumentParser(description="Polymarket Micro-Bet Trading Bot")
    parser.add_argument("--live", action="store_true", help="Enable live trading (real money)")
    parser.add_argument("--backtest", action="store_true", help="Run backtest simulation")
    parser.add_argument("--dashboard", action="store_true", help="Start dashboard only")
    parser.add_argument("--log-level", default="INFO", help="Log level (DEBUG, INFO, WARNING, ERROR)")
    args = parser.parse_args()

    setup_logging(args.log_level)

    if args.backtest:
        run_backtest()
    elif args.dashboard:
        run_dashboard()
    else:
        asyncio.run(run_bot(live=args.live))


if __name__ == "__main__":
    main()
