from __future__ import annotations

import asyncio
import json

import httpx

from app.llm import SearchDecision, _decision_from_tool_call
from app.search import TavilyClient
from app.tools import (
    FrankfurterCurrencyClient,
    LocalTimeClient,
    MockWeatherClient,
    OpenMeteoWeatherClient,
    StooqStockClient,
    ToolClients,
    ToolError,
)
from conftest import settings_for


def test_weather_client_geocodes_and_formats_forecast(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if "geocoding-api" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "name": "New York",
                            "country": "United States",
                            "latitude": 40.71,
                            "longitude": -74.0,
                        }
                    ]
                },
            )
        assert request.url.params.get("latitude") == "40.71"
        return httpx.Response(
            200,
            json={
                "timezone": "America/New_York",
                "current": {
                    "time": "2026-12-17T18:00",
                    "temperature_2m": 4.5,
                    "apparent_temperature": 2.0,
                    "relative_humidity_2m": 61,
                    "weather_code": 2,
                    "wind_speed_10m": 18.0,
                },
                "daily": {
                    "time": ["2026-12-17"],
                    "weather_code": [3],
                    "temperature_2m_max": [7.0],
                    "temperature_2m_min": [1.0],
                    "precipitation_probability_max": [20],
                },
            },
        )

    async def scenario():
        settings = settings_for(tmp_path)
        client = OpenMeteoWeatherClient(settings, transport=httpx.MockTransport(handler))
        result = await client.get_weather("New York", days=1)
        assert "Weather for New York, United States" in result.context
        assert "Partly cloudy" in result.context
        assert "4.5" in result.context
        assert result.sources[0]["url"].startswith("https://open-meteo.com/")
        assert "2026-12-17" in result.sources[0]["published_date"]

    asyncio.run(scenario())


def test_stock_client_parses_stooq_csv(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("s") == "aapl.us"
        return httpx.Response(
            200,
            text="Symbol,Date,Time,Open,High,Low,Close,Volume\nAAPL.US,2026-12-17,16:00:00,270.0,276.5,269.1,275.25,1234567\n",
            headers={"content-type": "text/csv"},
        )

    async def scenario():
        settings = settings_for(tmp_path)
        client = StooqStockClient(settings, transport=httpx.MockTransport(handler))
        result = await client.get_quote("AAPL")
        assert "AAPL quote" in result.context
        assert "275.25" in result.context
        assert result.sources[0]["published_date"] == "2026-12-17"

    asyncio.run(scenario())


def test_currency_client_converts(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("from") == "USD"
        assert request.url.params.get("to") == "INR"
        return httpx.Response(200, json={"date": "2026-12-17", "rates": {"INR": 8950.0}})

    async def scenario():
        settings = settings_for(tmp_path)
        client = FrankfurterCurrencyClient(settings, transport=httpx.MockTransport(handler))
        result = await client.convert(100, "USD", "INR")
        assert "100 USD = 8950.00 INR" in result.context
        assert result.sources[0]["published_date"] == "2026-12-17"

    asyncio.run(scenario())


def test_time_client_and_mock_weather():
    async def scenario():
        clock = LocalTimeClient()
        result = await clock.get_current_time("Asia/Kolkata")
        assert "Asia/Kolkata" in result.context
        try:
            await clock.get_current_time("Not/AZone")
        except ToolError:
            pass
        else:  # pragma: no cover
            raise AssertionError("expected ToolError for bad timezone")

        mock = await MockWeatherClient().get_weather("Mohali")
        assert "Weather for Mohali" in mock.context
        assert mock.sources[0]["url"].startswith("https://")

    asyncio.run(scenario())


def test_tavily_extract_normalizes_content(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["urls"] == ["https://example.com/article"]
        assert payload["format"] == "markdown"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://example.com/article",
                        "title": "Example Article",
                        "raw_content": "# Heading\n\nSome readable body text.",
                    }
                ]
            },
        )

    async def scenario():
        settings = settings_for(tmp_path, tavily_api_key="tvly-testkey")
        client = TavilyClient(settings, transport=httpx.MockTransport(handler))
        sources = await client.extract(["https://example.com/article"])
        assert len(sources) == 1
        assert sources[0]["title"] == "Example Article"
        assert "readable body text" in sources[0]["snippet"]

    asyncio.run(scenario())


def test_decision_validation_filters_domains_and_tools():
    tavily = _decision_from_tool_call(
        "tavily_search",
        {
            "query": "flutter jobs mohali last 48 hours",
            "time_range": "day",
            "include_domains": ["linkedin.com", "evil.example.com", "indeed.com"],
        },
    )
    assert tavily is not None
    assert tavily.tool == "tavily_search"
    assert tavily.time_range == "day"
    assert tavily.arguments["include_domains"] == ["linkedin.com", "indeed.com"]

    weather = _decision_from_tool_call("get_weather", {"location": "New York", "days": 99})
    assert weather is not None and weather.tool == "get_weather"
    assert weather.arguments["days"] == 7

    assert _decision_from_tool_call("get_weather", {"location": ""}) is None
    assert _decision_from_tool_call("fetch_url", {"url": "http://insecure.example.com"}) is None
    assert _decision_from_tool_call("unknown_tool", {"query": "x"}) is None


class WeatherFakeLLM:
    provider_name = "fake"
    model = "fake-weather-model"

    def __init__(self) -> None:
        self.captured_messages = None

    async def decide_search(self, messages):
        return SearchDecision(
            query="weather in New York",
            tool="get_weather",
            arguments={"location": "New York", "days": 1},
        )

    async def stream(self, messages, *, max_tokens=None):
        self.captured_messages = messages
        yield {"type": "text", "text": "In New York it is partly cloudy [1](https://open-meteo.com/)."}
        yield {"type": "usage", "usage": {"input_tokens": 15, "output_tokens": 8}}


def test_stream_weather_tool_persists_structured_source(make_app, make_api):
    fake_llm = WeatherFakeLLM()
    bundle = ToolClients(weather=MockWeatherClient())
    app = make_app(llm=fake_llm, search_client=None, tool_clients=bundle)
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "What's the weather in New York today?")
    names = [name for name, _payload in events]
    assert names.count("search_status") == 2
    assert names.index("search_status") < names.index("text_delta")

    complete = dict(events)["message_complete"]
    assert len(complete["sources"]) == 1
    assert "open-meteo" in complete["sources"][0]["url"]

    captured = "\n".join(str(m.get("content", "")) for m in fake_llm.captured_messages)
    assert "Weather for New York" in captured
    assert "Tool result (get_weather)" in captured

    assistant = api.messages(thread_id)["items"][1]
    assert assistant["sources"][0]["title"].startswith("Weather for New York")
    assert isinstance(assistant["ttft_ms"], int)
