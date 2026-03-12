"""
AI Signal Engine - uses LLMs, news, and analyst recommendations to evaluate markets.

Pulls recent news, searches for analyst opinions, and generates probability
estimates that may differ from the market's implied probability.
"""
import json
import logging
from dataclasses import dataclass
from typing import Optional

import httpx

from config.settings import AIConfig
from bot.scanner import MarketData

logger = logging.getLogger(__name__)


@dataclass
class AISignal:
    condition_id: str
    question: str
    market_probability: float
    model_probability: float
    confidence: float  # 0-1
    reasoning: str
    news_summary: str
    signal_type: str  # "ai_analysis"


class AISignalEngine:
    """Generates probability signals using LLMs, news, and analyst opinions."""

    SYSTEM_PROMPT = """You are a quantitative analyst evaluating prediction markets.
Given a market question, current probability, recent news, and analyst recommendations,
estimate the TRUE probability of the event occurring. Be calibrated and precise.

Pay special attention to forecasts from recognized analysts, forecasters, and domain experts.
Their predictions should carry significant weight in your estimate.

Respond ONLY with valid JSON in this exact format:
{
    "model_probability": <float between 0 and 1>,
    "confidence": <float between 0 and 1>,
    "reasoning": "<brief explanation>"
}"""

    def __init__(self, config: AIConfig):
        self.config = config
        self._http = httpx.AsyncClient(timeout=30.0)
        self._ai_client = None

    async def close(self):
        await self._http.aclose()

    def _get_ai_client(self):
        if self._ai_client is not None:
            return self._ai_client

        if self.config.provider == "anthropic":
            import anthropic
            self._ai_client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
        else:
            import openai
            self._ai_client = openai.AsyncOpenAI(api_key=self.config.openai_api_key)
        return self._ai_client

    async def generate_signal(
        self, market: MarketData, news_context: str = ""
    ) -> Optional[AISignal]:
        """Generate an AI probability signal for a market."""
        try:
            if not news_context:
                news_context = await self._fetch_news(market.question)

            analyst_opinions = await self._search_analyst_opinions(market.question)

            prompt = self._build_prompt(market, news_context, analyst_opinions)
            response = await self._call_llm(prompt)

            if response is None:
                return None

            parsed = json.loads(response)

            return AISignal(
                condition_id=market.condition_id,
                question=market.question,
                market_probability=market.probability_yes,
                model_probability=float(parsed["model_probability"]),
                confidence=float(parsed["confidence"]),
                reasoning=parsed["reasoning"],
                news_summary=news_context[:500],
                signal_type="ai_analysis",
            )
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.error(f"Failed to parse AI response for {market.condition_id}: {e}")
            return None

    async def generate_signals_batch(
        self, markets: list[MarketData], max_signals: int = 20
    ) -> list[AISignal]:
        """Generate signals for multiple markets."""
        signals = []
        for market in markets[:max_signals]:
            signal = await self.generate_signal(market)
            if signal:
                signals.append(signal)
        return signals

    async def _search_analyst_opinions(self, question: str) -> str:
        """Search the web for analyst recommendations on this market topic."""
        if not self.config.serpapi_key:
            return "No analyst search available (SERPAPI_KEY not configured)."

        try:
            search_query = f"{question} analyst prediction recommendation"
            resp = await self._http.get(
                "https://serpapi.com/search.json",
                params={
                    "q": search_query,
                    "api_key": self.config.serpapi_key,
                    "num": 5,
                },
            )
            resp.raise_for_status()
            data = resp.json()

            results = []
            for r in data.get("organic_results", [])[:5]:
                title = r.get("title", "")
                snippet = r.get("snippet", "")
                source = r.get("displayed_link", "")
                results.append(f"- [{source}] {title}: {snippet}")

            return "\n".join(results) if results else "No analyst opinions found."
        except httpx.HTTPError as e:
            logger.warning(f"Analyst search failed: {e}")
            return "Analyst search unavailable."

    async def _fetch_news(self, query: str) -> str:
        """Fetch recent news related to a market question."""
        if not self.config.news_api_key:
            return "No news data available."

        try:
            search_terms = " ".join(query.split()[:8])
            resp = await self._http.get(
                "https://newsapi.org/v2/everything",
                params={
                    "q": search_terms,
                    "sortBy": "publishedAt",
                    "pageSize": 5,
                    "apiKey": self.config.news_api_key,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            articles = data.get("articles", [])
            if not articles:
                return "No recent news found."

            summaries = []
            for a in articles[:5]:
                summaries.append(f"- {a.get('title', '')}: {a.get('description', '')}")
            return "\n".join(summaries)
        except httpx.HTTPError as e:
            logger.warning(f"News fetch failed: {e}")
            return "News fetch failed."

    def _build_prompt(self, market: MarketData, news: str, analyst_opinions: str = "") -> str:
        return f"""Evaluate this prediction market:

Question: {market.question}
Description: {market.description[:500] if market.description else 'N/A'}
Category: {market.category}
Current Market Probability (YES): {market.probability_yes:.4f} ({market.probability_yes*100:.2f}%)
End Date: {market.end_date}
Liquidity: ${market.liquidity_usd:,.0f}
24h Volume: ${market.volume_24h:,.0f}

Recent News:
{news}

Analyst Recommendations (from web search):
{analyst_opinions}

Give extra weight to predictions from recognized analysts and domain experts.
Estimate the TRUE probability that the YES outcome occurs.
Focus on whether the market is mispricing this event.
Respond with JSON only."""

    async def _call_llm(self, prompt: str) -> Optional[str]:
        """Call the configured LLM provider."""
        try:
            client = self._get_ai_client()

            if self.config.provider == "anthropic":
                response = await client.messages.create(
                    model=self.config.model,
                    max_tokens=self.config.max_tokens,
                    system=self.SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": prompt}],
                )
                return response.content[0].text
            else:
                response = await client.chat.completions.create(
                    model=self.config.model,
                    max_tokens=self.config.max_tokens,
                    messages=[
                        {"role": "system", "content": self.SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                )
                return response.choices[0].message.content

        except Exception as e:
            logger.error(f"LLM call failed: {e}")
            return None
