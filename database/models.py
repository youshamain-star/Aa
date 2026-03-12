"""
SQLAlchemy ORM models for the trading system database.
"""
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum as PyEnum

from sqlalchemy import (
    Column, Integer, String, Float, DateTime, Boolean, Text, Numeric,
    ForeignKey, Index, Enum, UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class TradeDirection(PyEnum):
    BUY = "buy"
    SELL = "sell"


class TradeStatus(PyEnum):
    PENDING = "pending"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    FAILED = "failed"


class SignalType(PyEnum):
    AI_ANALYSIS = "ai_analysis"
    NEWS_EVENT = "news_event"
    PRICE_MOVEMENT = "price_movement"
    LIQUIDITY_CHANGE = "liquidity_change"


class Market(Base):
    __tablename__ = "markets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    condition_id = Column(String(256), unique=True, nullable=False, index=True)
    question = Column(Text, nullable=False)
    description = Column(Text)
    category = Column(String(128))
    end_date = Column(DateTime(timezone=True))

    # Outcome tokens
    outcome_yes_token_id = Column(String(256))
    outcome_no_token_id = Column(String(256))

    # Current market state
    probability_yes = Column(Float)
    probability_no = Column(Float)
    best_ask_yes = Column(Float)
    best_bid_yes = Column(Float)
    best_ask_no = Column(Float)
    best_bid_no = Column(Float)
    spread = Column(Float)
    liquidity_usd = Column(Float)
    volume_24h = Column(Float)

    # Metadata
    is_active = Column(Boolean, default=True)
    resolved = Column(Boolean, default=False)
    resolution_outcome = Column(String(16))
    source_url = Column(Text)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    trades = relationship("Trade", back_populates="market", lazy="selectin")
    signals = relationship("Signal", back_populates="market", lazy="selectin")

    __table_args__ = (
        Index("ix_markets_active_prob", "is_active", "probability_yes"),
        Index("ix_markets_category", "category"),
    )


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False, index=True)
    condition_id = Column(String(256), nullable=False)

    # Trade details
    direction = Column(Enum(TradeDirection), nullable=False)
    outcome = Column(String(16), nullable=False)  # "yes" or "no"
    price = Column(Numeric(18, 8), nullable=False)
    size = Column(Numeric(18, 8), nullable=False)  # Number of shares
    cost = Column(Numeric(18, 8), nullable=False)  # Total cost in USD
    potential_payout = Column(Numeric(18, 8))
    expected_value = Column(Numeric(18, 8))

    # Execution
    order_id = Column(String(256))
    status = Column(Enum(TradeStatus), default=TradeStatus.PENDING)
    fill_price = Column(Numeric(18, 8))
    fill_size = Column(Numeric(18, 8))
    fees = Column(Numeric(18, 8), default=0)
    slippage = Column(Numeric(18, 8))

    # Risk context
    bankroll_at_trade = Column(Numeric(18, 8))
    bet_pct_of_bankroll = Column(Numeric(18, 8))
    daily_exposure_at_trade = Column(Numeric(18, 8))

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    executed_at = Column(DateTime(timezone=True))
    resolved_at = Column(DateTime(timezone=True))

    # Result (filled after market resolves)
    pnl = Column(Numeric(18, 8))
    is_winner = Column(Boolean)

    # Dry run flag
    is_dry_run = Column(Boolean, default=True)

    # Relationships
    market = relationship("Market", back_populates="trades")

    __table_args__ = (
        Index("ix_trades_status", "status"),
        Index("ix_trades_created", "created_at"),
    )


class Position(Base):
    __tablename__ = "positions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False)
    condition_id = Column(String(256), nullable=False, index=True)
    outcome = Column(String(16), nullable=False)

    # Position details
    total_shares = Column(Numeric(18, 8), default=0)
    average_entry_price = Column(Numeric(18, 8))
    total_cost = Column(Numeric(18, 8), default=0)
    current_value = Column(Numeric(18, 8))
    unrealized_pnl = Column(Numeric(18, 8))
    realized_pnl = Column(Numeric(18, 8), default=0)

    is_open = Column(Boolean, default=True)
    opened_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    closed_at = Column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("condition_id", "outcome", name="uq_position_market_outcome"),
    )


class Signal(Base):
    __tablename__ = "signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False, index=True)
    signal_type = Column(Enum(SignalType), nullable=False)

    # Signal data
    model_probability = Column(Float)
    market_probability = Column(Float)
    probability_delta = Column(Float)
    confidence = Column(Float)  # 0-1
    reasoning = Column(Text)

    # Source
    source = Column(String(256))
    raw_data = Column(Text)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    # Relationships
    market = relationship("Market", back_populates="signals")


class PerformanceMetric(Base):
    __tablename__ = "performance_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

    # Portfolio
    bankroll = Column(Numeric(18, 8))
    total_invested = Column(Numeric(18, 8))
    total_pnl = Column(Numeric(18, 8))
    unrealized_pnl = Column(Numeric(18, 8))

    # Performance
    roi_pct = Column(Float)
    win_rate = Column(Float)
    sharpe_ratio = Column(Float)
    max_drawdown_pct = Column(Float)
    profit_factor = Column(Float)

    # Activity
    total_trades = Column(Integer)
    open_positions = Column(Integer)
    daily_trades = Column(Integer)
    daily_exposure = Column(Numeric(18, 8))

    # Risk
    circuit_breaker_active = Column(Boolean, default=False)
