import httpx
import pytest

from api import voice2voice

BASE = "http://localhost:8000/"


def make_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url=BASE)


@pytest.fixture
def use_client(monkeypatch):
    clients = []

    def install(handler):
        client = make_client(handler)
        clients.append(client)
        monkeypatch.setattr(voice2voice, "get_api_client", lambda: client)

    yield install

    return clients


async def test_download_rejects_foreign_host(tmp_path, use_client):
    use_client(lambda request: httpx.Response(200, content=b"abc"))

    with pytest.raises(ValueError, match="Untrusted"):
        await voice2voice.download_translated_audio("http://evil.example/a.mp3", str(tmp_path / "a.mp3"))

    assert not (tmp_path / "a.mp3").exists()


async def test_download_saves_file_from_api_host(tmp_path, use_client):
    use_client(lambda request: httpx.Response(200, content=b"audio-bytes"))

    path = await voice2voice.download_translated_audio("files/a.mp3", str(tmp_path / "a.mp3"))

    assert path.read_bytes() == b"audio-bytes"


async def test_download_enforces_declared_size_limit(tmp_path, use_client, monkeypatch):
    monkeypatch.setattr(voice2voice, "MAX_OUTPUT_SIZE", 10)
    use_client(lambda request: httpx.Response(200, content=b"x" * 100))

    with pytest.raises(ValueError, match="size limit"):
        await voice2voice.download_translated_audio("files/a.mp3", str(tmp_path / "a.mp3"))

    assert not (tmp_path / "a.mp3").exists()


async def test_download_enforces_streamed_size_limit(tmp_path, use_client, monkeypatch):
    monkeypatch.setattr(voice2voice, "MAX_OUTPUT_SIZE", 10)

    async def body():
        for _ in range(3):
            yield b"12345678"

    use_client(lambda request: httpx.Response(200, content=body()))

    with pytest.raises(ValueError, match="size limit"):
        await voice2voice.download_translated_audio("files/a.mp3", str(tmp_path / "a.mp3"))

    assert not (tmp_path / "a.mp3").exists()  # the partial file is removed


async def test_translate_audio_returns_validated_result(tmp_path, use_client):
    audio = tmp_path / "in.ogg"
    audio.write_bytes(b"ogg")

    payload = {
        "recognized_text": "hello",
        "translated_text": "salam",
        "audio_url": "files/a.mp3",
        "audio_filename": "a.mp3",
    }
    use_client(lambda request: httpx.Response(200, json=payload))

    result = await voice2voice.translate_audio(str(audio), "en", "fa")

    assert result == payload


async def test_translate_audio_rejects_incomplete_response(tmp_path, use_client):
    audio = tmp_path / "in.ogg"
    audio.write_bytes(b"ogg")

    use_client(lambda request: httpx.Response(200, json={"recognized_text": "hello"}))

    with pytest.raises(ValueError, match="Missing or invalid API field"):
        await voice2voice.translate_audio(str(audio), "en", "fa")
