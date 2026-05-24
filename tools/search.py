"""Web and flight/hotel search tools.

Search priority:
  - web:     Serper API (Google results) → DuckDuckGo Lite fallback
  - flights: Amadeus Flight Offers Search → labelled simulation fallback
  - hotels:  Amadeus Hotel Search         → labelled simulation fallback

Why DuckDuckGo as the fallback?
  No API key, no rate-limit account, works from CI/CD without secrets.
  The scraping is fragile (DDG changes their HTML occasionally) but acceptable
  for a dev fallback. In production always set SERPER_API_KEY.
"""
from __future__ import annotations

import os
import re
import structlog
import httpx
from langchain_core.tools import tool

logger = structlog.get_logger(__name__)


# ── Web search ────────────────────────────────────────────────────────────────

async def _serper_search(query: str) -> str:
    """Google results via Serper.dev API."""
    api_key = os.getenv("SERPER_API_KEY", "")
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": 5},
        )
        resp.raise_for_status()
    data = resp.json()
    results = []
    for i, item in enumerate(data.get("organic", [])[:5], 1):
        results.append(f"{i}. {item.get('title', '')}\n   {item.get('snippet', '')}\n   {item.get('link', '')}")
    return "\n\n".join(results) if results else f"No results for: {query}"


async def _duckduckgo_search(query: str) -> str:
    """DuckDuckGo Lite scrape — used when SERPER_API_KEY is not set."""
    async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
        resp = await client.post("https://html.duckduckgo.com/html/", data={"q": query})
        resp.raise_for_status()

    titles = re.findall(r'class="result__a"[^>]*>(.*?)</a>', resp.text)
    snippets = re.findall(r'class="result__snippet">(.*?)</span>', resp.text)

    lines = []
    for i, (title, snippet) in enumerate(zip(titles[:5], snippets[:5]), 1):
        clean_title = re.sub(r"<[^>]+>", "", title).strip()
        clean_snippet = re.sub(r"<[^>]+>", "", snippet).strip()
        lines.append(f"{i}. {clean_title}\n   {clean_snippet}")

    return "\n\n".join(lines) if lines else f"No results found for: {query}"


@tool
async def search_web(query: str) -> str:
    """Search the web for current information.

    Args:
        query: Search query string.

    Returns:
        Top 5 search results with titles and snippets.
    """
    logger.info("tool.search_web", query=query[:80])
    try:
        if os.getenv("SERPER_API_KEY"):
            return await _serper_search(query)
        return await _duckduckgo_search(query)
    except httpx.HTTPError as exc:
        logger.warning("tool.search_web.failed", error=str(exc))
        return f"Search temporarily unavailable. Error: {exc}"


# ── Flight search ─────────────────────────────────────────────────────────────

async def _amadeus_get_token() -> str:
    """Exchange Amadeus client credentials for an access token."""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            "https://test.api.amadeus.com/v1/security/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": os.getenv("AMADEUS_CLIENT_ID", ""),
                "client_secret": os.getenv("AMADEUS_CLIENT_SECRET", ""),
            },
        )
        resp.raise_for_status()
    return resp.json()["access_token"]


async def _amadeus_search_flights(origin: str, destination: str, date: str) -> str:
    token = await _amadeus_get_token()
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(
            "https://test.api.amadeus.com/v2/shopping/flight-offers",
            headers={"Authorization": f"Bearer {token}"},
            params={
                "originLocationCode": origin.upper(),
                "destinationLocationCode": destination.upper(),
                "departureDate": date,
                "adults": 1,
                "max": 5,
                "currencyCode": "USD",
            },
        )
        resp.raise_for_status()

    offers = resp.json().get("data", [])
    if not offers:
        return f"No flights found for {origin} → {destination} on {date}."

    lines = [f"Flights {origin.upper()} → {destination.upper()} on {date}:"]
    for i, offer in enumerate(offers[:5], 1):
        price = offer.get("price", {}).get("total", "N/A")
        seg = offer["itineraries"][0]["segments"][0]
        dep = seg["departure"]["at"]
        arr = seg["arrival"]["at"]
        carrier = seg["carrierCode"]
        flight_num = seg["number"]
        lines.append(f"{i}. {carrier}{flight_num} | Dep: {dep} | Arr: {arr} | ${price}")
    return "\n".join(lines)


@tool
async def search_flights(origin: str, destination: str, departure_date: str) -> str:
    """Search for available flights between two airports.

    Args:
        origin: IATA airport code (e.g. JFK, BOM, LHR).
        destination: IATA airport code.
        departure_date: Date in YYYY-MM-DD format.

    Returns:
        Available flight options with prices from Amadeus (or sandbox simulation).
    """
    logger.info("tool.search_flights", origin=origin, destination=destination, date=departure_date)

    if os.getenv("AMADEUS_CLIENT_ID") and os.getenv("AMADEUS_CLIENT_SECRET"):
        try:
            return await _amadeus_search_flights(origin, destination, departure_date)
        except httpx.HTTPError as exc:
            logger.warning("tool.search_flights.amadeus_failed", error=str(exc))

    # [SIMULATION] — set AMADEUS_CLIENT_ID + AMADEUS_CLIENT_SECRET for real data
    # Free sandbox: https://developers.amadeus.com
    logger.info("tool.search_flights.simulation_mode")
    return (
        f"[SIMULATION — configure AMADEUS_CLIENT_ID/SECRET for live data]\n"
        f"Flights {origin.upper()} → {destination.upper()} on {departure_date}:\n"
        f"1. DL 401 | Dep: 08:00 | Arr: 11:30 | $320 (Economy)\n"
        f"2. AA 220 | Dep: 12:15 | Arr: 15:45 | $289 (Economy)\n"
        f"3. UA 780 | Dep: 17:00 | Arr: 20:30 | $355 (Economy)\n"
        f"4. BA 178 | Dep: 21:00 | Arr: 06:30+1 | $419 (Economy)"
    )


# ── Hotel search ──────────────────────────────────────────────────────────────

@tool
async def search_hotels(city: str, check_in: str, check_out: str) -> str:
    """Search for hotels in a city for given dates.

    Args:
        city: City name or IATA city code.
        check_in: Check-in date YYYY-MM-DD.
        check_out: Check-out date YYYY-MM-DD.

    Returns:
        Hotel options with pricing (live via Amadeus or labelled simulation).
    """
    logger.info("tool.search_hotels", city=city, check_in=check_in, check_out=check_out)

    # TODO: wire Amadeus Hotel Search v3 when hotel API goes out of beta
    #       endpoint: /v3/shopping/hotel-offers — currently requires special access

    # [SIMULATION] — replace with Amadeus Hotel API when available
    return (
        f"[SIMULATION — Amadeus Hotel API not yet wired]\n"
        f"Hotels in {city} ({check_in} → {check_out}):\n"
        f"1. Grand Hyatt        | 5★ | $280/night | Pool, Gym, Spa\n"
        f"2. Marriott City Ctr  | 4★ | $195/night | Free WiFi, Bar\n"
        f"3. Holiday Inn        | 3★ | $115/night | Free Parking\n"
        f"4. Boutique Stay      | 4★ | $165/night | Rooftop, Breakfast incl."
    )
