"""Recursive local-media discovery with per-file failure isolation."""

from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISREG
from typing import Protocol

from metadata_polisher.domain.errors import Issue, MediaErrorCode
from metadata_polisher.domain.media import FileVersion, LocalMediaFile, MediaReadResult, UnsupportedMediaFile
from metadata_polisher.execution.cancellation import CancellationToken, NeverCancelledToken
from metadata_polisher.formats.base import (
    MediaFormatAdapter,
    MediaFormatError,
    PreparedRead,
    ScanReader,
    StreamScanReader,
)
from metadata_polisher.infrastructure.filesystem import (
    RECOVERY_DIRECTORY_PREFIX,
    read_descriptor_version,
    read_file_version,
)
from metadata_polisher.rename.windows import is_staging_filename
from metadata_polisher.scanner.filename_hints import extract_filename_hints


# Depend on the registry contract so discovery can be exercised with small
# fake adapters while real content probing remains owned by format adapters.
class FormatRegistry(Protocol):
    @property
    def supported_extensions(self) -> frozenset[str]: ...

    def detect(self, path: Path) -> MediaFormatAdapter | None: ...


@dataclass(frozen=True)
class ScanResult:
    """Supported files, visible future formats, and isolated scan problems."""

    supported_files: tuple[LocalMediaFile, ...]
    unsupported_files: tuple[UnsupportedMediaFile, ...]
    issues: tuple[Issue, ...]
    # Media read failures remain isolated, but an unseen directory or entry
    # prevents this snapshot from replacing a previously reviewed library.
    complete: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "supported_files", tuple(self.supported_files))
        object.__setattr__(self, "unsupported_files", tuple(self.unsupported_files))
        object.__setattr__(self, "issues", tuple(self.issues))


_KNOWN_UNSUPPORTED_EXTENSIONS = frozenset({".ape", ".ogg", ".opus", ".wma", ".wv"})


def _path_sort_key(path: Path, root: Path) -> tuple[str, str]:
    relative_path = path.relative_to(root).as_posix()

    return relative_path.casefold(), relative_path


def _contextualise_issue(issue: Issue, path: Path) -> Issue:
    return Issue(
        code=issue.code,
        message=f"{issue.message} File: {path}",
        technical_detail=issue.technical_detail,
    )


def _probe_issue(path: Path, extension: str, error: Exception | None = None) -> Issue:
    if error is None:
        detail = f"No registered adapter accepted content with extension {extension}."
    else:
        detail = f"{type(error).__name__}: {error}"

    return Issue(
        code=MediaErrorCode.CORRUPT_FILE,
        message=f"Could not identify readable media content for {path}.",
        technical_detail=detail,
    )


def _unexpected_read_issue(path: Path, error: Exception) -> Issue:
    code = MediaErrorCode.PERMISSION_DENIED if isinstance(error, PermissionError) else MediaErrorCode.TAG_READ_FAILED

    return Issue(
        code=code,
        message=f"Could not read metadata from {path}.",
        technical_detail=f"{type(error).__name__}: {error}",
    )


def _read_metadata(
    registry: FormatRegistry, path: Path, extension: str,
) -> tuple[str, MediaReadResult, FileVersion] | Issue:
    # Keep the parsed container (including artwork) local to this call so it
    # can be released before the next file is opened, even on a failed read.
    reader = registry.scan_stream_reader(path) if isinstance(registry, StreamScanReader) else None
    with path.open("rb") if reader is not None else nullcontext() as stream:
        def version() -> FileVersion:
            # The open descriptor detects in-place edits but cannot tell whether
            # the path was redirected. Apply reopens the path before any write or rename.
            return read_descriptor_version(stream.fileno()) if stream is not None else read_file_version(path)

        initial_version = version()
        try:
            if reader is not None:
                assert stream is not None
                prepared = reader(stream)
            elif isinstance(registry, ScanReader):
                prepared = registry.prepare_scan(path)
            else:
                adapter = registry.detect(path)
                prepared = PreparedRead.from_adapter(adapter, path) if adapter is not None else None
        except Exception as error:
            return _probe_issue(path, extension, error)

        if prepared is None:
            return _probe_issue(path, extension)

        # A recognised container with damaged tags is a read failure. Do not
        # retry it as another format or discard the adapter's specific issue.
        result = prepared.read()
        if version() != initial_version:
            return Issue(
                code=MediaErrorCode.SOURCE_CHANGED,
                message=f"The file changed during scanning. Scan it again before reviewing: {path}.",
            )

        return prepared.format_id, result, initial_version


def scan_media(
    root: Path,
    registry: FormatRegistry,
    *,
    cancellation: CancellationToken | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> ScanResult:
    """Scan only local files, retaining deterministic order and partial success."""
    active_cancellation = cancellation if cancellation is not None else NeverCancelledToken()
    active_cancellation.raise_if_cancelled()
    supported_files: list[LocalMediaFile] = []
    unsupported_files: list[UnsupportedMediaFile] = []
    issues: list[Issue] = []
    supported_extensions = frozenset(extension.casefold() for extension in registry.supported_extensions)
    discovered_files: list[Path] = []
    complete = True

    def discovery_failed(error: OSError, path: Path | None = None) -> None:
        nonlocal complete
        complete = False

        if path is None:
            path = Path(error.filename) if error.filename is not None else root

        code = (
            MediaErrorCode.PERMISSION_DENIED if isinstance(error, PermissionError)
            else MediaErrorCode.TAG_READ_FAILED
        )
        issues.append(
            Issue(
                code=code,
                message=f"Could not inspect {path} during the folder scan.",
                technical_detail=f"{type(error).__name__}: {error}",
            )
        )

    # Path.rglob() and is_file() suppress filesystem errors. Walk reports
    # inaccessible directories, while explicit stat keeps missing or denied
    # entries visible instead of presenting an incomplete scan as success.
    for directory, directory_names, file_names in root.walk(on_error=discovery_failed):
        active_cancellation.raise_if_cancelled()
        # Retained transaction output is evidence for manual recovery. Pruning
        # its subtree also keeps original-looking media names out of Apply.
        directory_names[:] = [
            name for name in directory_names if not name.casefold().startswith(RECOVERY_DIRECTORY_PREFIX)
        ]
        directory_names.sort(key=lambda name: (name.casefold(), name))

        for name in sorted(file_names, key=lambda name: (name.casefold(), name)):
            active_cancellation.raise_if_cancelled()
            if is_staging_filename(name):
                continue
            path = directory / name

            try:
                is_file = S_ISREG(path.stat().st_mode)
            except OSError as error:
                discovery_failed(error, path)
                continue

            if is_file:
                discovered_files.append(path)

    active_cancellation.raise_if_cancelled()
    # Filesystem enumeration order is not stable. Sort before reading so
    # result order, progress and subsequent grouping are reproducible.
    files = sorted(discovered_files, key=lambda path: _path_sort_key(path, root))
    total = len(files)

    if on_progress is not None:
        # Current always means the number of discovered filesystem files that
        # have been completely inspected, including ignored non-audio files.
        on_progress(0, total)

    active_cancellation.raise_if_cancelled()

    for current, path in enumerate(files, start=1):
        active_cancellation.raise_if_cancelled()
        extension = path.suffix.casefold()

        try:
            # Registered formats take precedence so adding a future adapter upgrades
            # an extension without requiring a second scanner policy change.
            if extension in supported_extensions:
                try:
                    result = _read_metadata(registry, path, extension)
                    if isinstance(result, Issue):
                        issues.append(result)
                        continue

                    format_id, read_result, file_version = result
                except MediaFormatError as error:
                    issues.append(_contextualise_issue(error.issue, path))
                    continue
                except Exception as error:
                    issues.append(_unexpected_read_issue(path, error))
                    continue

                supported_files.append(
                    LocalMediaFile(
                        path=path,
                        format_id=format_id,
                        read_result=read_result,
                        filename_hints=extract_filename_hints(path),
                        file_version=file_version,
                    )
                )
                issues.extend(_contextualise_issue(issue, path) for issue in read_result.issues)
            elif extension in _KNOWN_UNSUPPORTED_EXTENSIONS:
                unsupported_files.append(UnsupportedMediaFile(path=path))
        # Advance progress for every inspected file, including early continues
        # from probe/read failures, so progress does not stall on bad files.
        finally:
            if on_progress is not None:
                on_progress(current, total)

    active_cancellation.raise_if_cancelled()

    return ScanResult(
        supported_files=tuple(supported_files),
        unsupported_files=tuple(unsupported_files),
        issues=tuple(issues),
        complete=complete,
    )
