import stat

import pytest

from services import audio


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "DOWNLOAD_DIR", tmp_path)
    return tmp_path


@pytest.mark.parametrize(
    ("name", "mime", "expected"),
    [
        ("a.WAV", None, "wav"),
        ("a.mp3", "audio/mpeg", "mp3"),
        (None, "audio/x-m4a", "m4a"),
        ("voice", "audio/ogg", "ogg"),
        ("a.pdf", "application/pdf", None),
        ("a.flac", "audio/flac", None),
        (None, None, None),
    ],
)
def test_extension_for(name, mime, expected):
    assert audio.extension_for(name, mime) == expected


async def test_saved_files_are_found_by_translation_id(downloads):
    (downloads / "12_in_abc.ogg").write_bytes(b"x")
    (downloads / "12_out_def.mp3").write_bytes(b"x")
    (downloads / "123_in_zzz.ogg").write_bytes(b"x")  # a different id must not match

    assert (await audio.find_saved_input(12)).name == "12_in_abc.ogg"
    assert (await audio.find_saved_output(12)).name == "12_out_def.mp3"
    assert await audio.find_saved_input(5) is None


def test_verify_download_rules(downloads, monkeypatch):
    monkeypatch.setattr(audio, "MAX_FILE_SIZE", 10)
    empty = downloads / "empty.ogg"
    empty.write_bytes(b"")
    big = downloads / "big.ogg"
    big.write_bytes(b"x" * 11)
    ok = downloads / "ok.ogg"
    ok.write_bytes(b"x" * 10)

    audio.verify_download(ok)

    with pytest.raises(audio.MediaError) as error:
        audio.verify_download(empty)
    assert error.value.kind == "bad_audio" and not empty.exists()  # an empty file holds no audio

    with pytest.raises(audio.MediaError) as error:
        audio.verify_download(big)
    assert error.value.kind == "too_large" and big.exists()  # a real recording is never deleted

    with pytest.raises(audio.MediaError):
        audio.verify_download(downloads / "missing.ogg")


async def test_without_ffmpeg_the_mp3_is_sent_as_is(downloads, monkeypatch):
    monkeypatch.setattr(audio, "FFMPEG", None)
    source = downloads / "1_out_a.mp3"
    source.write_bytes(b"mp3")

    assert await audio.prepare_voice_note(source) == (source, False)


async def test_ffmpeg_conversion_produces_a_temporary_ogg(downloads, monkeypatch):
    fake = downloads / "fake-ffmpeg"
    fake.write_text('#!/bin/sh\nfor last; do :; done\necho opus > "$last"\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(audio, "FFMPEG", str(fake))

    source = downloads / "1_out_a.mp3"
    source.write_bytes(b"mp3")

    path, temporary = await audio.prepare_voice_note(source)

    assert temporary is True
    assert path.name == "1_out_a.voice.ogg" and path.read_text().strip() == "opus"
    assert source.exists()  # the saved MP3 is untouched


async def test_failed_ffmpeg_falls_back_to_the_original(downloads, monkeypatch):
    fake = downloads / "fake-ffmpeg"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(audio, "FFMPEG", str(fake))

    source = downloads / "1_out_a.mp3"
    source.write_bytes(b"mp3")

    assert await audio.prepare_voice_note(source) == (source, False)
