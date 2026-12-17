"""Extra deterministic tools (weather, stocks, currency, time) behind one bundle."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from .config import Settings


class ToolError(RuntimeError):
    """Raised when a tool call fails; chat degrades to a normal answer."""


@dataclass
class ToolResult:
    """Normalised tool output: UI sources plus context text for the model."""

    sources: list[dict[str, Any]] = field(default_factory=list)
    context: str = ""


@dataclass
class ToolClients:
    """Bundle of tool clients the chat service can dispatch to."""

    weather: Any = None
    stock: Any = None
    currency: Any = None
    clock: Any = None
    calculator: Any = None


def _clean(value: Any, max_chars: int = 600) -> str:
    """Collapse whitespace and clip text to a safe length."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[: max_chars - 1].rstrip() + "…" if len(text) > max_chars else text


def _source(title: str, url: str, snippet: str, published_date: str | None = None) -> dict[str, Any]:
    """Build one source record in the same shape as web-search sources."""
    return {
        "title": _clean(title, 200) or url,
        "url": url,
        "snippet": _clean(snippet, 1200),
        "published_date": published_date,
        "score": None,
    }


# ---------------------------------------------------------------------------
# Weather (Open-Meteo, no key required)
# ---------------------------------------------------------------------------

WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Freezing drizzle",
    57: "Freezing drizzle",
    61: "Light rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Freezing rain",
    71: "Light snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Light rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Snow showers",
    86: "Snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Thunderstorm with heavy hail",
}


class OpenMeteoWeatherClient:
    """Live weather via Open-Meteo geocoding + forecast APIs."""

    provider_name = "open-meteo"

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        """Remember endpoint settings and an optional test transport."""
        self.settings = settings
        self._transport = transport

    async def get_weather(self, location: str, *, days: int = 3) -> ToolResult:
        """Resolve a place name and return its current + daily forecast."""
        place = re.sub(r"\s+", " ", str(location or "")).strip()
        if len(place) < 2:
            raise ToolError("A location is required for weather")
        timeout = httpx.Timeout(self.settings.search_timeout_seconds, connect=5.0, pool=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                geo = await client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": place, "count": 1, "language": "en", "format": "json"},
                )
                if geo.status_code >= 400:
                    raise ToolError(f"Place lookup failed with HTTP {geo.status_code}")
                results = geo.json().get("results") or []
                if not results:
                    raise ToolError(f"Could not find weather location: {place}")
                top = results[0]
                forecast = await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": top["latitude"],
                        "longitude": top["longitude"],
                        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
                        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                        "timezone": "auto",
                        "forecast_days": max(1, min(int(days or 3), 7)),
                    },
                )
                if forecast.status_code >= 400:
                    raise ToolError(f"Weather forecast failed with HTTP {forecast.status_code}")
                data = forecast.json()
        except httpx.HTTPError as exc:
            raise ToolError("Weather request failed") from exc
        except ToolError:
            raise
        except (ValueError, KeyError, TypeError) as exc:
            raise ToolError("Weather response was malformed") from exc

        name = str(top.get("name") or place)
        country = str(top.get("country") or "").strip()
        display = f"{name}, {country}" if country else name
        current = data.get("current") or {}
        daily = data.get("daily") or {}
        code = current.get("weather_code")
        condition = WEATHER_CODES.get(code, "Unknown")
        lines = [
            f"Weather for {display} ({data.get('timezone', 'local time')}, observed {current.get('time', 'now')}):",
            f"- Now: {condition}, {current.get('temperature_2m')}°C (feels like {current.get('apparent_temperature')}°C), "
            f"humidity {current.get('relative_humidity_2m')}%, wind {current.get('wind_speed_10m')} km/h",
        ]
        dates = daily.get("time") or []
        highs = daily.get("temperature_2m_max") or []
        lows = daily.get("temperature_2m_min") or []
        codes = daily.get("weather_code") or []
        rain = daily.get("precipitation_probability_max") or []
        for index, day in enumerate(dates[:7]):
            lines.append(
                f"- {day}: {WEATHER_CODES.get(codes[index], 'Unknown') if index < len(codes) else ''}, "
                f"{lows[index] if index < len(lows) else '?'}–{highs[index] if index < len(highs) else '?'}°C, "
                f"rain chance {rain[index] if index < len(rain) and rain[index] is not None else 'n/a'}%"
            )
        summary = "\n".join(lines)
        url = (
            "https://open-meteo.com/"
            f"?latitude={top.get('latitude')}&longitude={top.get('longitude')}"
        )
        return ToolResult(
            sources=[_source(f"Weather for {display} — Open-Meteo", url, summary, str(current.get("time") or "")[:16] or None)],
            context=summary,
        )


class MockWeatherClient:
    """Deterministic weather for offline demos/tests."""

    provider_name = "mock-weather"

    async def get_weather(self, location: str, *, days: int = 3) -> ToolResult:
        """Return a canned forecast mentioning the requested place."""
        place = re.sub(r"\s+", " ", str(location or "")).strip() or "Unknown"
        digest = int(hashlib.sha256(place.lower().encode()).hexdigest()[:2], 16)
        temp = 8 + digest % 22
        summary = (
            f"Weather for {place} (mock):\n"
            f"- Now: Partly cloudy, {temp}°C (feels like {temp - 1}°C), humidity 55%, wind 12 km/h\n"
            f"- Today: {temp - 3}–{temp + 3}°C, rain chance 20%"
        )
        return ToolResult(
            sources=[_source(f"Weather for {place} — Open-Meteo (mock)", "https://open-meteo.com/", summary)],
            context=summary,
        )


# ---------------------------------------------------------------------------
# Stock quotes (Stooq CSV, no key required)
# ---------------------------------------------------------------------------

_SYMBOL_RE = re.compile(r"^[A-Za-z0-9.\-]{1,16}$")


class StooqStockClient:
    """Live delayed quotes via Stooq's public CSV endpoint."""

    provider_name = "stooq"

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        """Remember endpoint settings and an optional test transport."""
        self.settings = settings
        self._transport = transport

    async def get_quote(self, symbol: str) -> ToolResult:
        """Fetch the latest quote row for a ticker symbol."""
        raw = str(symbol or "").strip()
        if not _SYMBOL_RE.match(raw):
            raise ToolError("Invalid stock symbol")
        stooq_symbol = raw.lower() if "." in raw else f"{raw.lower()}.us"
        display = raw.upper()
        timeout = httpx.Timeout(self.settings.search_timeout_seconds, connect=5.0, pool=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.get(
                    "https://stooq.com/q/l/",
                    params={"s": stooq_symbol, "f": "sd2t2ohlcv", "h": "1", "e": "csv"},
                )
        except httpx.HTTPError as exc:
            raise ToolError("Stock quote request failed") from exc
        if response.status_code >= 400:
            raise ToolError(f"Stock quote failed with HTTP {response.status_code}")
        rows = list(csv.DictReader(io.StringIO(response.text)))
        if not rows or not rows[0].get("Close") or rows[0].get("Close") == "N/D":
            raise ToolError(f"No quote found for symbol {display}")
        row = rows[0]
        summary = (
            f"{display} quote ({row.get('Date')} {row.get('Time')}): "
            f"close {row.get('Close')}, open {row.get('Open')}, "
            f"high {row.get('High')}, low {row.get('Low')}, volume {row.get('Volume')}. "
            "Delayed quote data, not investment advice."
        )
        return ToolResult(
            sources=[_source(f"{display} stock quote — Stooq", "https://stooq.com/", summary, str(row.get("Date") or "") or None)],
            context=summary,
        )


class MockStockClient:
    """Deterministic stock quote for offline demos/tests."""

    provider_name = "mock-stock"

    async def get_quote(self, symbol: str) -> ToolResult:
        """Return a canned quote mentioning the requested symbol."""
        display = str(symbol or "UNKNOWN").strip().upper() or "UNKNOWN"
        digest = int(hashlib.sha256(display.encode()).hexdigest()[:4], 16)
        price = 40 + digest % 460
        summary = f"{display} quote (mock): close {price:.2f}, open {price - 2:.2f}, high {price + 3:.2f}, low {price - 4:.2f}. Delayed mock data."
        return ToolResult(
            sources=[_source(f"{display} stock quote — Stooq (mock)", "https://stooq.com/", summary)],
            context=summary,
        )


# ---------------------------------------------------------------------------
# Currency conversion (Frankfurter/ECB, no key required)
# ---------------------------------------------------------------------------


class FrankfurterCurrencyClient:
    """Live conversion via Frankfurter's public ECB-rates API."""

    provider_name = "frankfurter"

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        """Remember endpoint settings and an optional test transport."""
        self.settings = settings
        self._transport = transport

    async def convert(self, amount: float, from_currency: str, to_currency: str) -> ToolResult:
        """Convert an amount between two currencies using ECB reference rates."""
        source_ccy = str(from_currency or "").strip().upper()
        target_ccy = str(to_currency or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", source_ccy) or not re.fullmatch(r"[A-Z]{3}", target_ccy):
            raise ToolError("Currency codes must be 3 letters, like USD or INR")
        value = float(amount or 0)
        timeout = httpx.Timeout(self.settings.search_timeout_seconds, connect=5.0, pool=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.get(
                    "https://api.frankfurter.app/latest",
                    params={"amount": value, "from": source_ccy, "to": target_ccy},
                )
        except httpx.HTTPError as exc:
            raise ToolError("Currency conversion request failed") from exc
        if response.status_code >= 400:
            raise ToolError(f"Currency conversion failed with HTTP {response.status_code}")
        try:
            data = response.json()
            rate_value = float((data.get("rates") or {})[target_ccy])
        except (ValueError, KeyError, TypeError) as exc:
            raise ToolError("Currency response was malformed") from exc
        summary = (
            f"{value:g} {source_ccy} = {rate_value:.2f} {target_ccy} "
            f"(ECB reference rates, {data.get('date', 'latest')})."
        )
        return ToolResult(
            sources=[_source(f"{source_ccy} to {target_ccy} — Frankfurter (ECB)", "https://www.frankfurter.app/", summary, str(data.get("date") or "") or None)],
            context=summary,
        )


class MockCurrencyClient:
    """Deterministic conversion for offline demos/tests."""

    provider_name = "mock-currency"

    async def convert(self, amount: float, from_currency: str, to_currency: str) -> ToolResult:
        """Return a canned conversion using a fixed USD-based table."""
        rates = {"USD": 1.0, "INR": 83.5, "EUR": 0.92, "GBP": 0.79}
        source_ccy = str(from_currency or "USD").strip().upper()
        target_ccy = str(to_currency or "INR").strip().upper()
        if source_ccy not in rates or target_ccy not in rates:
            raise ToolError(f"Mock currency does not support {source_ccy}->{target_ccy}")
        converted = float(amount or 0) / rates[source_ccy] * rates[target_ccy]
        summary = f"{float(amount or 0):g} {source_ccy} = {converted:.2f} {target_ccy} (mock ECB-style rates)."
        return ToolResult(
            sources=[_source(f"{source_ccy} to {target_ccy} — Frankfurter (mock)", "https://www.frankfurter.app/", summary)],
            context=summary,
        )


# ---------------------------------------------------------------------------
# Current time (computed locally, no API)
# ---------------------------------------------------------------------------


class LocalTimeClient:
    """Current date/time in an IANA timezone, computed on this machine."""

    provider_name = "local-clock"

    async def get_current_time(self, timezone_name: str = "UTC") -> ToolResult:
        """Return the current date/time for an IANA timezone name."""
        tz_name = str(timezone_name or "UTC").strip() or "UTC"
        try:
            tz = ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ToolError(f"Unknown timezone: {tz_name}") from exc
        now = datetime.now(tz)
        summary = (
            f"Current time in {tz_name}: {now.strftime('%A, %d %B %Y, %I:%M %p')} "
            f"({now.strftime('%H:%M')}, UTC offset {now.strftime('%z')})."
        )
        return ToolResult(
            sources=[_source(f"Current time — {tz_name}", f"https://time.is/{tz_name}", summary, now.date().isoformat())],
            context=summary,
        )


class CalculatorTool:
    """Safe arithmetic evaluator over a whitelisted AST (never eval())."""

    provider_name = "calculator"

    def evaluate(self, expression: str) -> ToolResult:
        """Evaluate a numeric expression like (1200*0.18)+45 and format the result."""
        import ast as _ast
        import math as _math

        expr = str(expression or "").strip()
        if not expr or len(expr) > 200:
            raise ToolError("Expression is empty or too long")
        try:
            tree = _ast.parse(expr, mode="eval")
        except SyntaxError as exc:
            raise ToolError("Could not parse that expression") from exc
        functions = {
            "sqrt": _math.sqrt,
            "abs": abs,
            "round": round,
            "min": min,
            "max": max,
        }

        def visit(node: Any) -> float:
            """Recursively evaluate one whitelisted AST node."""
            if isinstance(node, _ast.Expression):
                return visit(node.body)
            if isinstance(node, _ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, _ast.UnaryOp) and isinstance(node.op, (_ast.UAdd, _ast.USub)):
                value = visit(node.operand)
                return value if isinstance(node.op, _ast.UAdd) else -value
            if isinstance(node, _ast.BinOp):
                left, right = visit(node.left), visit(node.right)
                if isinstance(node.op, _ast.Add):
                    return left + right
                if isinstance(node.op, _ast.Sub):
                    return left - right
                if isinstance(node.op, _ast.Mult):
                    return left * right
                if isinstance(node.op, _ast.Div):
                    if right == 0:
                        raise ToolError("Division by zero")
                    return left / right
                if isinstance(node.op, _ast.FloorDiv):
                    if right == 0:
                        raise ToolError("Division by zero")
                    return left // right
                if isinstance(node.op, _ast.Mod):
                    if right == 0:
                        raise ToolError("Division by zero")
                    return left % right
                if isinstance(node.op, _ast.Pow):
                    if abs(right) > 12:
                        raise ToolError("Exponent too large")
                    return left**right
                raise ToolError("Unsupported operator")
            if (
                isinstance(node, _ast.Call)
                and isinstance(node.func, _ast.Name)
                and node.func.id in functions
                and not node.keywords
            ):
                return float(functions[node.func.id](*[visit(a) for a in node.args]))
            raise ToolError("Unsupported expression")

        result = visit(tree)
        formatted = f"{result:,.6f}".rstrip("0").rstrip(".") if abs(result) < 1e15 else str(result)
        summary = f"{expr} = {formatted}"
        return ToolResult(
            sources=[_source(f"Calculator: {summary}", "https://www.desmos.com/scientific", summary)],
            context=summary,
        )


def create_tool_clients(settings: Settings) -> ToolClients | None:
    """Build live or mock tool clients, or None when tools are switched off."""
    if settings.search_enabled == "off":
        return None
    if settings.resolved_provider() == "mock":
        return ToolClients(
            weather=MockWeatherClient(),
            stock=MockStockClient(),
            currency=MockCurrencyClient(),
            clock=LocalTimeClient(),
            calculator=CalculatorTool(),
        )
    return ToolClients(
        weather=OpenMeteoWeatherClient(settings),
        stock=StooqStockClient(settings),
        currency=FrankfurterCurrencyClient(settings),
        clock=LocalTimeClient(),
        calculator=CalculatorTool(),
    )
