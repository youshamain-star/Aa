"""
Central configuration for the Polymarket trading system.
All settings are loaded from environment variables with sensible defaults.
"""
import os
from dataclasses import dataclass, field
from enum import Enum

from dotenv import load_dotenv
load_dotenv()


class Environment(Enum):
    DEV = "dev"
    STAGING = "staging"
    PRODUCTION = "production"


@dataclass(frozen=True)
class DatabaseConfig:
    host: str = os.getenv("DB_HOST", "localhost")
    port: int = int(os.getenv("DB_PORT", "5432"))
    name: str = os.getenv("DB_NAME", "polymarket_bot")
    user: str = os.getenv("DB_USER", "postgres")
    password: str = os.getenv("DB_PASSWORD", "postgres")

    @property
    def url(self) -> str:
        return f"postgresql+asyncpg://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"

    @property
    def sync_url(self) -> str:
        return f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"


@dataclass(frozen=True)
class RedisConfig:
    host: str = os.getenv("REDIS_HOST", "localhost")
    port: int = int(os.getenv("REDIS_PORT", "6379"))
    db: int = int(os.getenv("REDIS_DB", "0"))

    @property
    def url(self) -> str:
        return f"redis://{self.host}:{self.port}/{self.db}"


@dataclass(frozen=True)
class PolymarketConfig:
    api_base_url: str = os.getenv("POLYMARKET_API_URL", "https://clob.polymarket.com")
    gamma_url: str = os.getenv("POLYMARKET_GAMMA_URL", "https://gamma-api.polymarket.com")
    chain_id: int = int(os.getenv("CHAIN_ID", "137"))  # Polygon mainnet
    private_key: str = os.getenv("POLYMARKET_PRIVATE_KEY", "")
    api_key: str = os.getenv("POLYMARKET_API_KEY", "")
    api_secret: str = os.getenv("POLYMARKET_API_SECRET", "")
    api_passphrase: str = os.getenv("POLYMARKET_API_PASSPHRASE", "")
    rpc_url: str = os.getenv("POLYGON_RPC_URL", "https://polygon-rpc.com")


@dataclass(frozen=True)
class StrategyConfig:
    # Bankroll
    initial_bankroll: float = float(os.getenv("INITIAL_BANKROLL", "10.0"))

    # Micro-bet parameters
    min_bet_size: float = float(os.getenv("MIN_BET_SIZE", "0.25"))
    max_bet_size: float = float(os.getenv("MAX_BET_SIZE", "1.00"))
    default_bet_size: float = float(os.getenv("DEFAULT_BET_SIZE", "0.50"))

    # Filters
    max_probability: float = float(os.getenv("MAX_PROBABILITY", "0.95"))
    min_payout_multiple: float = float(os.getenv("MIN_PAYOUT_MULTIPLE", "1.0"))
    min_liquidity_usd: float = float(os.getenv("MIN_LIQUIDITY_USD", "0.0"))
    min_ev_threshold: float = float(os.getenv("MIN_EV_THRESHOLD", "0.0"))
    min_volume_usd: float = float(os.getenv("MIN_VOLUME_USD", "1000000.0"))
    max_hours_to_expiry: float = float(os.getenv("MAX_HOURS_TO_EXPIRY", "24.0"))

    # Risk limits
    max_exposure_per_market_pct: float = float(os.getenv("MAX_EXPOSURE_PER_MARKET_PCT", "0.15"))  # 15%
    max_daily_exposure_pct: float = float(os.getenv("MAX_DAILY_EXPOSURE_PCT", "0.50"))  # 50%
    max_drawdown_pct: float = float(os.getenv("MAX_DRAWDOWN_PCT", "0.20"))  # 20%
    circuit_breaker_loss_pct: float = float(os.getenv("CIRCUIT_BREAKER_LOSS_PCT", "0.20"))


@dataclass(frozen=True)
class AIConfig:
    provider: str = os.getenv("AI_PROVIDER", "anthropic")  # "anthropic" or "openai"
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    model: str = os.getenv("AI_MODEL", "claude-sonnet-4-20250514")
    news_api_key: str = os.getenv("NEWS_API_KEY", "")
    serpapi_key: str = os.getenv("SERPAPI_KEY", "")
    max_tokens: int = int(os.getenv("AI_MAX_TOKENS", "2048"))


@dataclass(frozen=True)
class BotConfig:
    scan_interval_seconds: int = int(os.getenv("SCAN_INTERVAL_SECONDS", "300"))  # 5 minutes
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    dry_run: bool = os.getenv("DRY_RUN", "true").lower() == "true"
    environment: Environment = Environment(os.getenv("ENVIRONMENT", "dev"))


@dataclass(frozen=True)
class AppConfig:
    db: DatabaseConfig = field(default_factory=DatabaseConfig)
    redis: RedisConfig = field(default_factory=RedisConfig)
    polymarket: PolymarketConfig = field(default_factory=PolymarketConfig)
    strategy: StrategyConfig = field(default_factory=StrategyConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    bot: BotConfig = field(default_factory=BotConfig)


def get_config() -> AppConfig:
    return AppConfig()
