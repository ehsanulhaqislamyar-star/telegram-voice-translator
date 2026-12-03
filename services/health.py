import time

import httpx

from api.client import get_api_client


async def check_api_health() -> dict:
    """Ping the translation API (the languages endpoint) with a short timeout."""
    started = time.perf_counter()

    try:
        response = await get_api_client().get("api/languages", timeout=httpx.Timeout(5.0))
        response.raise_for_status()
        data = response.json()
    except httpx.TimeoutException:
        return {"ok": False, "reason": "timed out after 5 s"}
    except httpx.HTTPStatusError as error:
        return {"ok": False, "reason": f"HTTP {error.response.status_code}"}
    except (httpx.HTTPError, ValueError) as error:
        return {"ok": False, "reason": type(error).__name__}

    return {
        "ok": True,
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "languages": len(data) if isinstance(data, list) else None,
    }
