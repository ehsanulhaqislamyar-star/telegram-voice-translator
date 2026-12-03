import pytest

from services import translator


async def test_rejects_non_mp3_result(monkeypatch, tmp_path):
    async def fake_translate(**kwargs):
        return {
            "recognized_text": "a",
            "translated_text": "b",
            "audio_url": "files/x.wav",
            "audio_filename": "x.wav",
        }

    monkeypatch.setattr(translator, "translate_audio", fake_translate)

    with pytest.raises(ValueError, match="Unexpected audio format"):
        await translator.process_voice(str(tmp_path / "in.ogg"), "en", "fa")


async def test_output_uses_random_local_name_not_api_name(monkeypatch, tmp_path):
    seen = {}

    async def fake_translate(**kwargs):
        return {
            "recognized_text": "a",
            "translated_text": "b",
            "audio_url": "files/../../etc/passwd.mp3",
            "audio_filename": "../../etc/passwd.mp3",
        }

    async def fake_download(audio_url, destination):
        seen["destination"] = destination
        return destination

    monkeypatch.setattr(translator, "translate_audio", fake_translate)
    monkeypatch.setattr(translator, "download_translated_audio", fake_download)
    monkeypatch.setattr(translator, "DOWNLOAD_DIR", tmp_path)

    result = await translator.process_voice(str(tmp_path / "in.ogg"), "en", "fa")

    assert seen["destination"].startswith(str(tmp_path))
    assert "passwd" not in seen["destination"]
    assert result["audio_path"] == seen["destination"]


async def test_stage_callback_and_translation_id_in_output_name(monkeypatch, tmp_path):
    stages = []

    async def fake_translate(**kwargs):
        assert kwargs["filename"] == "audio.m4a"
        assert kwargs["content_type"] == "audio/mp4"
        return {
            "recognized_text": "a",
            "translated_text": "b",
            "audio_url": "files/x.mp3",
            "audio_filename": "x.mp3",
        }

    async def fake_download(audio_url, destination):
        return destination

    async def on_stage(name):
        stages.append(name)

    monkeypatch.setattr(translator, "translate_audio", fake_translate)
    monkeypatch.setattr(translator, "download_translated_audio", fake_download)
    monkeypatch.setattr(translator, "DOWNLOAD_DIR", tmp_path)

    result = await translator.process_voice(
        str(tmp_path / "in.m4a"), "en", "fa", translation_id=42, on_stage=on_stage
    )

    assert stages == ["generating"]
    assert "/42_out_" in result["audio_path"]
