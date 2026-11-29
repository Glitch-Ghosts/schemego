from urllib.parse import urlparse

import httpx

from ..config import settings


class ExternalServiceError(Exception):
    """Search/AI provider missing, rate-limited or failing."""


def host_of(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _rank(url: str) -> int:
    h = host_of(url)
    return 0 if (h.endswith((".gov.in", ".nic.in", ".gov")) or "gov." in h) else 1  # official sources first


async def search_web(queries: list[str], per_query: int = 6) -> list[dict]:
    """Live web search via Tavily (free tier). Returns [{title, url, content}]."""
    if not settings.tavily_api_key:
        raise ExternalServiceError("TAVILY_API_KEY is not configured")
    found: dict[str, dict] = {}
    async with httpx.AsyncClient(timeout=30) as client:
        for q in queries:
            try:
                r = await client.post(
                    "https://api.tavily.com/search",
                    headers={"Authorization": f"Bearer {settings.tavily_api_key}"},
                    json={"query": q, "search_depth": "basic", "max_results": per_query, "include_answer": False},
                )
            except httpx.HTTPError as e:
                raise ExternalServiceError(f"Search request failed ({type(e).__name__})")
            if r.status_code != 200:
                raise ExternalServiceError(f"Search API error {r.status_code}: {r.text[:200]}")
            for item in r.json().get("results", []):
                url = item.get("url")
                if url and url not in found:
                    found[url] = {"title": item.get("title", ""), "url": url, "content": (item.get("content") or "")[:1800]}
    return sorted(found.values(), key=lambda x: _rank(x["url"]))[:14]
