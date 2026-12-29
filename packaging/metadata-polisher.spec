# -*- mode: python ; coding: utf-8 -*-
"""Portable onedir build; application state belongs beside the executable."""

from pathlib import Path
from struct import pack

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import collect_submodules

# SPECPATH is supplied by PyInstaller. It anchors source discovery independently
# of the shell's working directory; the resulting executable has no source path
# dependency because the analysed modules are collected into the portable folder.
project_root = Path(SPECPATH).resolve().parent
qml_dir = project_root / "src" / "metadata_polisher" / "ui" / "quick" / "qml"


def windows_icon():
    """Build the EXE icon from the same SVG that Qt uses at runtime."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage

    source = QImage(str(qml_dir / "MetadataPolisher.svg"))
    if source.isNull():
        raise ValueError("Could not load the Metadata Polisher logo")

    sizes = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
    # An ICO starts with a six-byte header and one 16-byte directory entry
    # per image. A zero width or height denotes 256 pixels in that entry.
    directory = bytearray(pack("<HHH", 0, 1, len(sizes)))
    images = bytearray()
    data_start = len(directory) + 16 * len(sizes)
    for size in sizes:
        frame = source.scaledToWidth(size, Qt.TransformationMode.SmoothTransformation)
        buffer = QBuffer()
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not frame.save(buffer, "PNG"):
            raise ValueError(f"Could not encode the {size}px Windows icon")

        dimension = size if size < 256 else 0
        directory.extend(pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, buffer.size(), data_start + len(images)))
        images.extend(buffer.data())

    icon = Path(workpath) / "MetadataPolisher.ico"
    icon.write_bytes(directory + images)
    return str(icon)


analysis = Analysis(
    [str(project_root / "src" / "metadata_polisher" / "__main__.py")],
    pathex=[str(project_root / "src")],
    binaries=[],
    # Keep the project's licence and dependency guidance with every local build.
    # These two documents alone do not fulfil third-party binary redistribution.
    datas=[
        (str(project_root / "LICENSE"), "."),
        (str(project_root / "THIRD_PARTY_NOTICES.md"), "."),
        # Keep the desktop scene next to its Python loader in frozen builds.
        (str(qml_dir), "metadata_polisher/ui/quick/qml"),
    ],
    # RapidFuzz chooses compiled CPU-specific modules dynamically. Its modules
    # must be present even when static analysis cannot follow that selection.
    # Its bundled PyInstaller hook/tests are build tooling, not runtime modules.
    hiddenimports=collect_submodules(
        "rapidfuzz",
        filter=lambda name: name != "rapidfuzz.__pyinstaller" and not name.startswith("rapidfuzz.__pyinstaller."),
    ),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Providers use the HTTPX client. Omit its optional CLI and the Pygments lexers.
    excludes=["httpx._main", "pygments"],
    noarchive=False,
    optimize=0,
)

# The dependency scanner can pick up ICU DLLs from an unrelated Poppler
# installation on PATH. Those copies can prevent the frozen QtCore module from
# loading. Limit this exclusion to the observed Poppler directory and DLLs so
# that binaries supplied by PySide6 or another dependency are still collected.
def is_unrelated_poppler_icu(binary):
    destination, source, kind = binary
    source_directory = tuple(part.casefold() for part in Path(source).parent.parts[-3:])

    return (
        kind == "BINARY"
        and Path(destination).name.casefold() in {"icuuc.dll", "icudt78.dll"}
        and source_directory == ("poppler", "library", "bin")
    )


application_binaries = [
    binary for binary in analysis.binaries if not is_unrelated_poppler_icu(binary)
]

# Keep the launcher small and collect dependencies into the onedir distribution;
# users need the complete resulting folder, including its _internal directory.
archive = PYZ(analysis.pure)
executable = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="MetadataPolisher",
    icon=windows_icon(),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    contents_directory="_internal",
)
collection = COLLECT(
    executable,
    application_binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="MetadataPolisher",
)
