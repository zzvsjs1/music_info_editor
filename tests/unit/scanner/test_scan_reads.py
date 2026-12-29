"""Exercise real format selection and decoding with disposable files and instrumented loaders."""

import io
import logging
from pathlib import Path

import pytest
from mutagen.flac import FLAC, Picture, StreamInfo, StrictFileObject, VCFLACDict

from metadata_polisher.domain.errors import Issue, MediaErrorCode
from metadata_polisher.domain.metadata import MetadataChange, MetadataField, Position
from metadata_polisher.formats.base import MediaFormatError
from metadata_polisher.formats.flac import FlacAdapter
from metadata_polisher.formats.mp3 import Mp3Adapter
from metadata_polisher.formats.mp4 import Mp4Adapter
from metadata_polisher.formats.registry import FormatRegistry
from metadata_polisher.formats.tak import TakAdapter
from metadata_polisher.formats.wave import WaveAdapter
from metadata_polisher.infrastructure.filesystem import read_file_version
from metadata_polisher.scanner.scanner import scan_media
from tests.unit.formats.test_flac import FakeFlacFile
from tests.unit.formats.test_mp3 import FakeMp3File
from tests.unit.formats.test_mp4 import FakeMp4File, FakeMp4Info
from tests.unit.formats.test_tak import FakeTakFile
from tests.unit.formats.test_wave import FakeWaveFile


@pytest.mark.parametrize(
    ("filename", "adapter_type", "file_type", "format_id"),
    [
        ("TRACK.FLAC", FlacAdapter, FakeFlacFile, "flac"),
        ("track.mp3", Mp3Adapter, FakeMp3File, "mp3"),
        ("track.m4a", Mp4Adapter, FakeMp4File, "mp4"),
        ("track.tak", TakAdapter, FakeTakFile, "tak"),
        ("track.wav", WaveAdapter, FakeWaveFile, "wave"),
    ],
)
def test_scan_loads_each_container_once_and_reloads_on_rescan(tmp_path, filename, adapter_type, file_type, format_id):
    path = tmp_path / filename
    path.touch()
    loads = []

    def load(source):
        loads.append(source)
        audio = file_type(None)
        audio.info.length = float(len(loads))
        return audio

    registry = FormatRegistry((adapter_type(loader=load),))
    for expected_duration in (1.0, 2.0):
        result = scan_media(tmp_path, registry)
        assert not result.issues
        (track,) = result.supported_files
        assert track.format_id == format_id
        assert loads == [path] * int(expected_duration)
        assert track.read_result.stream_info.duration_seconds == expected_duration


def test_single_load_probe_does_not_publish_tags_if_the_source_changes(tmp_path: Path) -> None:
    path = tmp_path / "track.flac"
    path.touch()

    def load(source):
        source.write_bytes(b"replaced while probing")
        return FakeFlacFile({"TITLE": ["Stale"]})

    result = scan_media(tmp_path, FormatRegistry((FlacAdapter(loader=load),)))
    assert not result.supported_files
    assert [issue.code for issue in result.issues] == [MediaErrorCode.SOURCE_CHANGED]


def test_scan_probes_in_order_and_skips_video_only_mp4(tmp_path: Path, caplog) -> None:
    path = tmp_path / "track.mp4"
    path.touch()
    calls = []

    def broken(_path):
        calls.append("broken")
        raise ValueError("invalid atom table")

    def candidate(name: str, codec: str) -> Mp4Adapter:
        def load(_path):
            calls.append(name)
            return FakeMp4File({"\xa9nam": [name]}, info=FakeMp4Info(codec=codec))

        return Mp4Adapter(loader=load)

    registry = FormatRegistry((
        Mp4Adapter(loader=broken), candidate("video", ""), candidate("audio", "aac"), candidate("later", "aac"),
    ))
    with caplog.at_level(logging.WARNING, logger="metadata_polisher.formats.registry"):
        result = scan_media(tmp_path, registry)

    assert "invalid atom table" in caplog.text and str(path) in caplog.text
    assert not result.issues
    assert result.supported_files[0].read_result.metadata.title == "audio"
    assert calls == ["broken", "video", "audio"]


def test_scan_keeps_a_decode_error_after_a_successful_probe(tmp_path: Path) -> None:
    path = tmp_path / "track.mp3"
    path.touch()
    loads = []
    issue = Issue(MediaErrorCode.TAG_READ_FAILED, "Damaged title.", technical_detail="invalid ID3 frame")

    class DamagedCodec:
        def read(self, _tags):
            raise MediaFormatError(path=path, issue=issue)

    def load(source):
        loads.append(source)
        return FakeMp3File(None)

    registry = FormatRegistry((Mp3Adapter(load, DamagedCodec()), Mp3Adapter(load)))
    result = scan_media(tmp_path, registry)

    assert not result.supported_files
    (failure,) = result.issues
    assert failure.code is MediaErrorCode.TAG_READ_FAILED
    assert str(path) in failure.message and failure.technical_detail == issue.technical_detail
    assert loads == [path]


def test_scan_indexes_flac_keys_once_for_all_fields_and_aliases(tmp_path: Path) -> None:
    (tmp_path / "track.flac").touch()

    class CountingComments(VCFLACDict):
        key_reads = 0

        def keys(self):
            self.key_reads += 1
            return super().keys()

    tags = CountingComments()
    tags.extend([("ARTIST", "One"), ("artist", "Two"), ("TrackNumber", "2"), ("TOTALTRACKS", "11")])
    registry = FormatRegistry((FlacAdapter(loader=lambda _: FakeFlacFile(tags)),))
    result = scan_media(tmp_path, registry)

    assert not result.issues
    metadata = result.supported_files[0].read_result.metadata
    assert metadata.artists == ("One", "Two")
    assert metadata.track == Position(number=2, total=11)
    assert tags.key_reads <= 1


def _flac_with_artwork(*, picture_last: bool) -> bytes:
    """A metadata-only FLAC with a large picture and a comment on either side of it."""
    info = StreamInfo(None)
    info.min_blocksize = info.max_blocksize = 4096
    info.min_framesize = info.max_framesize = info.md5_signature = 0
    info.sample_rate, info.total_samples = 44100, 4410
    info.channels, info.bits_per_sample = 2, 16
    picture = Picture()
    picture.type = 3
    picture.mime = "image/png"
    picture.desc = "Cover · 音楽"
    picture.data = b"synthetic pixels" * 65536
    tags = VCFLACDict()
    tags["TITLE"] = ["After scanning"]
    tags["CUSTOM"] = ["Unmanaged"]
    blocks = [info, tags, picture] if picture_last else [info, picture, tags]
    output = bytearray(b"fLaC")

    for index, block in enumerate(blocks):
        data = block.write()
        output.append(block.code | (0x80 if index == len(blocks) - 1 else 0))
        output.extend(len(data).to_bytes(3, "big"))
        output.extend(data)

    return bytes(output)


@pytest.mark.parametrize("truncated", [False, True])
def test_native_flac_scan_opens_one_read_only_stream_and_closes_it(tmp_path, monkeypatch, truncated):
    path = tmp_path / "track.FLAC"
    source = _flac_with_artwork(picture_last=True)
    path.write_bytes(source[:-1] if truncated else source)
    expected_version = read_file_version(path)
    opened = []
    real_open = io.open

    def record_open(file, *args, **kwargs):
        stream = real_open(file, *args, **kwargs)
        if not isinstance(file, int) and Path(file) == path:
            opened.append(stream)
        return stream

    # Path.open and Mutagen's filename loader use different Python entry points.
    with monkeypatch.context() as patch:
        patch.setattr(io, "open", record_open)
        patch.setattr("builtins.open", record_open)
        result = scan_media(tmp_path, FormatRegistry())

    assert [stream.mode for stream in opened] == ["rb"]
    assert opened[0].closed
    if truncated:
        assert not result.supported_files
        assert [issue.code for issue in result.issues] == [MediaErrorCode.CORRUPT_FILE]
    else:
        assert not result.issues
        (track,) = result.supported_files
        assert track.file_version == expected_version
        assert track.read_result.metadata.title == "After scanning"


def test_native_flac_scan_rejects_an_in_place_edit_during_decoding(tmp_path, monkeypatch):
    path = tmp_path / "track.flac"
    path.write_bytes(_flac_with_artwork(picture_last=False))
    decode = FlacAdapter._decode

    def edit_during_decode(adapter, audio):
        result = decode(adapter, audio)
        # An append changes the size even on filesystems with coarse timestamps.
        with path.open("ab") as writer:
            writer.write(b"external edit")
        return result

    monkeypatch.setattr(FlacAdapter, "_decode", edit_during_decode)
    result = scan_media(tmp_path, FormatRegistry())

    assert not result.supported_files
    assert [issue.code for issue in result.issues] == [MediaErrorCode.SOURCE_CHANGED]
    assert result.complete


@pytest.mark.parametrize("picture_last", (True, False))
def test_flac_scan_skips_image_bytes_but_writing_still_preserves_them(tmp_path, monkeypatch, picture_last):
    path = tmp_path / "track.flac"
    source = _flac_with_artwork(picture_last=picture_last)
    path.write_bytes(source)
    original = FLAC(path)
    sizes = []
    read = StrictFileObject.read

    def count_read(stream, size=-1):
        data = read(stream, size)
        sizes.append(len(data))
        return data

    with monkeypatch.context() as patch:
        patch.setattr(StrictFileObject, "read", count_read)
        result = scan_media(tmp_path, FormatRegistry())

    assert not result.issues
    (track,) = result.supported_files
    assert track.read_result == FlacAdapter().read(path)
    assert track.read_result.metadata.title == "After scanning"
    assert sum(sizes) < 1024
    assert path.read_bytes() == source

    FlacAdapter().write_changes(path, (MetadataChange(MetadataField.TITLE, "After scanning", "Revised"),))
    updated = FLAC(path)
    assert updated["TITLE"] == ["Revised"]
    assert updated["CUSTOM"] == ["Unmanaged"]
    assert updated.pictures == original.pictures


def test_flac_scan_rejects_truncated_final_picture(tmp_path):
    path = tmp_path / "bad.flac"
    path.write_bytes(_flac_with_artwork(picture_last=True)[:-1])
    result = scan_media(tmp_path, FormatRegistry())

    assert not result.supported_files
    assert len(result.issues) == 1
    assert str(path) in result.issues[0].message
