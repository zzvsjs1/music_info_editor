"""Exercise the library and review presentations with real model identities."""

from dataclasses import replace

from PySide6.QtCore import QPointF, Qt
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from metadata_polisher.domain.metadata import MetadataSnapshot
from metadata_polisher.ui.models.group_model import ALBUM_DETAILS_ROLE, GroupListModel, album_summary
from tests.ui.test_quick_table_interaction import viewport, visual_items
from tests.ui.test_quick_window import backend, open_review, scene  # noqa: F401
from tests.unit.session.test_review_editing import make_local_session, make_source


def test_album_details_do_not_claim_a_common_year_format_or_rate_when_they_differ(qapp):
    first = make_source("01.flac", MetadataSnapshot(date="2026-04-12"))
    second = make_source("02.flac", MetadataSnapshot(date="2026"))
    state = make_local_session(first, second)
    model = GroupListModel(state)
    assert model.index(0, 0).data(ALBUM_DETAILS_ROLE) == "2 tracks · 2026"
    assert album_summary(state.groups[0]) == "2 tracks · FLAC · 48 kHz"

    other = make_source("03.wav", MetadataSnapshot(date="2025"))
    stream = replace(other.read_result.stream_info, sample_rate=44_100)
    other = replace(other, format_id="wav", read_result=replace(other.read_result, stream_info=stream))
    state = make_local_session(first, other)
    model.set_session_state(state)
    assert model.index(0, 0).data(ALBUM_DETAILS_ROLE) == "2 tracks"
    assert album_summary(state.groups[0]) == "2 tracks · Mixed formats"
    assert album_summary(make_local_session(other).groups[0]) == "1 track · WAV · 44.1 kHz"


def test_status_arrow_opens_the_sorted_file_without_changing_inclusion(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    interface.setIncluded("first", True)
    interface.files.sortByColumn(2, True)
    table = window.findChild(QQuickItem, "fileTable")
    qtbot.wait(80)
    body = viewport(table)
    assert body.property("contentWidth") <= body.width()
    assert body.mapToItem(table, QPointF(0, body.height())).y() >= table.height() - 1
    items = list(visual_items(table))
    window._table_items = items
    action = next(item for item in items if item.objectName() == "reviewFileAction" and item.isVisible()
                  and item.parentItem().property("row") == 0)
    assert action.parentItem().property("stableId") == "second"
    point = action.mapToScene(QPointF(action.width() / 2, action.height() / 2)).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point)
    qtbot.waitUntil(lambda: interface.reviewVisible)
    assert interface.scopeFileIds == ["second"]
    assert interface.includedFileIds == ["first"]
    assert not interface.executor.pending


def test_artist_chips_show_stored_value_boundaries_after_an_edit(scene, qtbot):  # noqa: F811
    window, interface = scene
    source = make_source(metadata=MetadataSnapshot(artists=("Mira; Sol",)))
    interface.set_state(make_local_session(source))
    interface.selectFile(source.file_id, False)
    interface.selectField("artists")
    review = open_review(window, interface)
    assert interface.beginEdit() and interface.commitEdit("Mira\nSol")
    table = review.findChild(QQuickItem, "reviewTable")
    qtbot.wait(80)
    items = list(visual_items(table))
    review._table_items = items
    cells = {item.property("column"): item for item in items
             if item.isVisible() and item.property("stableId") == "artists"}

    def chips(column):
        tags = [item for item in visual_items(cells[column])
                if item.isVisible() and item.objectName() == "reviewTagValue"]
        assert all(not item.property("truncated") for item in tags)
        return [item.property("text") for item in tags]

    assert chips(2) == ["Mira; Sol"]
    assert chips(4) == ["Mira", "Sol"]
    assert cells[1].property("statusAccent") is True
