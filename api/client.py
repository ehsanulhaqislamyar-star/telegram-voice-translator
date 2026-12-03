import httpx

from config import VOICE2VOICE_API, VOICE2VOICE_API_KEY

_client: httpx.AsyncClient | None = None


def get_api_client() -> httpx.AsyncClient:
    global _client

    if _client is None or _client.is_closed:
        timeout = httpx.Timeout(
            180.0,
            connect=15.0,
            write=60.0,
            pool=15.0,
        )

        limits = httpx.Limits(
            max_connections=20,
            max_keepalive_connections=10,
        )

        headers = {}
        if VOICE2VOICE_API_KEY:
            headers["Authorization"] = f"Bearer {VOICE2VOICE_API_KEY}"

        _client = httpx.AsyncClient(
            base_url=VOICE2VOICE_API.rstrip("/") + "/",
            timeout=timeout,
            limits=limits,
            headers=headers,
            follow_redirects=False,
        )

    return _client


async def close_api_client():
    global _client

    if _client is not None and not _client.is_closed:
        await _client.aclose()

    _client = None
