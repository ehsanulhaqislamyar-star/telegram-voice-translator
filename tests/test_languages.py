import httpx
import pytest

from services import languages


@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    monkeypatch.setattr(languages, "_languages_cache", None)
    monkeypatch.setattr(languages, "_cache_timestamp", 0.0)
    monkeypatch.setattr(languages, "_last_failure", None)


def install_client(monkeypatch, handler):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://localhost:8000/")
    monkeypatch.setattr(languages, "get_api_client", lambda: client)
    return client


async def test_failure_triggers_backoff_instead_of_hammering_backend(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(500)

    install_client(monkeypatch, handler)

    with pytest.raises(RuntimeError):
        await languages.get_supported_languages()

    with pytest.raises(RuntimeError):
        await languages.get_supported_languages()

    assert len(calls) == 1  # the second call was short-circuited by the backoff


async def test_stale_cache_is_served_when_backend_fails(monkeypatch):
    payload = [{"name": "English", "code": "en"}, {"name": "Persian", "code": "fa"}]
    state = {"ok": True}

    def handler(request):
        return httpx.Response(200, json=payload) if state["ok"] else httpx.Response(500)

    install_client(monkeypatch, handler)

    assert await languages.get_supported_languages() == payload

    state["ok"] = False
    monkeypatch.setattr(languages, "_cache_timestamp", -10_000_000.0)  # force the cache to look old

    assert await languages.get_supported_languages() == payload


async def test_rejects_malformed_language_list(monkeypatch):
    install_client(monkeypatch, lambda request: httpx.Response(200, json=[{"name": "English"}]))

    with pytest.raises(RuntimeError):
        await languages.get_supported_languages()
