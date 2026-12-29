"""Deterministic format adapter selection by extension and content probe."""

import logging
from collections.abc import Callable, Iterable
from pathlib import Path

from metadata_polisher.formats.base import MediaFormatAdapter, PreparedRead, ScanReader, StreamProbe, StreamScanReader
from metadata_polisher.formats.flac import FlacAdapter
from metadata_polisher.formats.mp3 import Mp3Adapter
from metadata_polisher.formats.mp4 import Mp4Adapter
from metadata_polisher.formats.tak import TakAdapter
from metadata_polisher.formats.wave import WaveAdapter

LOGGER = logging.getLogger(__name__)


class FormatRegistry:
    """Select the first registered adapter that confirms it can handle a file."""

    def __init__(self, adapters: Iterable[MediaFormatAdapter] | None = None) -> None:
        if adapters is None:
            adapters = (
                FlacAdapter(),
                Mp3Adapter(),
                Mp4Adapter(),
                WaveAdapter(),
                TakAdapter(),
            )

        self._by_extension: dict[str, list[MediaFormatAdapter]] = {}
        for adapter in adapters:
            for extension in {suffix.casefold() for suffix in adapter.extensions}:
                self._by_extension.setdefault(extension, []).append(adapter)

        self._supported_extensions = frozenset(self._by_extension)

    @property
    def supported_extensions(self) -> frozenset[str]:
        """Normalised extensions owned by an installed adapter."""
        return self._supported_extensions

    def detect(self, path: Path) -> MediaFormatAdapter | None:
        """Probe matching-extension adapters in stable registration order."""
        return self._probe(path, lambda adapter: adapter if adapter.can_handle(path) else None)

    def prepare_scan(self, path: Path) -> PreparedRead | None:
        """Select a decoder without retaining parsed data on the shared adapters."""
        def prepare(adapter: MediaFormatAdapter) -> PreparedRead | None:
            if isinstance(adapter, ScanReader):
                return adapter.prepare_scan(path)

            return PreparedRead.from_adapter(adapter, path) if adapter.can_handle(path) else None

        return self._probe(path, prepare)

    def scan_stream_reader(self, path: Path) -> StreamProbe | None:
        # A chain of probes may include path-only loaders. Keep their original
        # order and fresh input rather than sharing a partially consumed stream.
        candidates = self._by_extension.get(path.suffix.casefold(), ())
        if len(candidates) != 1 or not isinstance(candidates[0], StreamScanReader):
            return None

        reader = candidates[0].scan_stream_reader(path)
        if reader is None:
            return None

        return lambda stream: self._probe(path, lambda _adapter: reader(stream))

    def _probe[T](self, path: Path, probe: Callable[[MediaFormatAdapter], T | None]) -> T | None:
        extension = path.suffix.casefold()

        # The suffix narrows the candidates; a content probe still has to
        # confirm the format, because filenames can be misleading or corrupt.
        for adapter in self._by_extension.get(extension, ()):
            try:
                match = probe(adapter)

                if match is not None:
                    return match
            except Exception:
                # Third-party parser probes can fail on a corrupt or misleadingly
                # named file. Keep other candidate adapters usable and preserve the
                # exception context in diagnostics rather than swallowing it silently.
                LOGGER.warning(
                    "Format probe failed for adapter %s and path %s",
                    adapter.format_id,
                    path,
                    exc_info=True,
                )

        return None
