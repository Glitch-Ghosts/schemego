import json
import asyncio
import httpx

from ..config import settings
from .search import ExternalServiceError


def _parse(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[4:] if text.lower().startswith("json") else text
    start, end = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1), max(text.rfind("}"), text.rfind("]"))
    if start < 0 or end < start:
        raise ValueError("no json")
    return json.loads(text[start:end + 1])

async def _gemini(client: httpx.AsyncClient, prompt: str) -> str:
    if not settings.gemini_api_key:
        raise ExternalServiceError("GEMINI_API_KEY is not configured")
    for attempt in range(3):
        r = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent",
            headers={"x-goog-api-key": settings.gemini_api_key},
            json={"contents": [{"parts": [{"text": prompt}]}],
                  "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}},
        )
        if r.status_code in (429, 500, 503, 504) and attempt < 2:
            await asyncio.sleep(4 * (attempt + 1))  # wait 4s, then 8s, then try again
            continue
        break
    if r.status_code != 200:
        raise ExternalServiceError(f"Gemini error {r.status_code}: {r.text[:200]}")
    try:
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError):
        raise ExternalServiceError("Gemini returned an empty response")
    
async def _groq(client: httpx.AsyncClient, prompt: str) -> str:
    if not settings.groq_api_key:
        raise ExternalServiceError("GROQ_API_KEY is not configured")
    r = await client.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        json={"model": settings.groq_model, "temperature": 0.1, "response_format": {"type": "json_object"},
              "messages": [{"role": "user", "content": prompt}]},
    )
    if r.status_code != 200:
        raise ExternalServiceError(f"Groq error {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"]


async def generate_json(prompt: str):
    """Ask the configured free-tier LLM for strict JSON (one retry on malformed output)."""
    call = _groq if settings.ai_provider.lower() == "groq" else _gemini
    async with httpx.AsyncClient(timeout=120) as client:
        for _ in range(2):
            try:
                text = await call(client, prompt)
            except httpx.HTTPError as e:
                raise ExternalServiceError(f"AI request failed ({type(e).__name__}). Try again in a minute.")
            try:
                return _parse(text)
            except ValueError:
                continue
    raise ExternalServiceError("AI returned invalid JSON twice")