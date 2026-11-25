from pathlib import Path

import pytest

from metadata_polisher.providers.vgmdb.parser import (
    parse_album_detail,
    parse_search_results,
)

FIXTURES = Path(__file__).parents[3] / "fixtures" / "providers" / "vgmdb"


# Stored HTML fixes the page shape for reproducible parsing tests. Passing
# these fixtures does not establish that the public site is reachable today.
def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_search_parser_preserves_language_script_variants_and_entities() -> None:
    first = parse_search_results(load_fixture("search_results.html"))[0]

    assert [(title.value, title.language, title.script) for title in first.titles] == [
        ("Adventure & Sea <Suite>", "en", "Latn"),
        ("冒険と海 組曲", "ja", "Jpan"),
        ("Bouken to Umi Suite", "ja", "Latn"),
    ]


def test_search_parser_keeps_distinct_printings_with_identical_titles() -> None:
    candidates = parse_search_results(load_fixture("search_results.html"))

    assert [candidate.release_id for candidate in candidates] == ["4242", "4243", "4244", "4245"]
    assert candidates[0].titles == candidates[1].titles
    assert candidates[0] != candidates[1]


def test_search_parser_normalises_full_iso_year_and_missing_dates() -> None:
    candidates = parse_search_results(load_fixture("search_results.html"))

    assert [candidate.date for candidate in candidates] == [
        "2003-03-19",
        "2003-03-19",
        "2003",
        None,
    ]


def test_search_parser_returns_lightweight_vgmdb_candidates() -> None:
    candidates = parse_search_results(load_fixture("search_results.html"))

    assert all(candidate.engine_id == "vgmdb" for candidate in candidates)
    assert all(candidate.source_id == "vgmdb" for candidate in candidates)
    assert all(candidate.album_artists == () for candidate in candidates)
    assert all(candidate.media == () for candidate in candidates)
    assert candidates[0].source_url == "https://vgmdb.net/album/4242"


def test_detail_parser_preserves_album_title_variants_and_entities() -> None:
    candidate = parse_album_detail(
        load_fixture("album_detail.html"),
        source_url="https://vgmdb.net/album/4242",
    )

    assert [(title.value, title.language, title.script) for title in candidate.titles] == [
        ("Adventure & Sea <Suite>", "en", "Latn"),
        ("冒険と海 組曲", "ja", "Jpan"),
        ("Bouken to Umi Suite", "ja", "Latn"),
    ]
    assert candidate.date == "2003-03-19"


# Parallel language tabs describe one track sequence per disc; merging must
# add title variants without multiplying tracks or crossing disc boundaries.
def test_detail_parser_merges_language_tracklists_by_disc_and_position() -> None:
    candidate = parse_album_detail(
        load_fixture("album_detail.html"),
        source_url="https://vgmdb.net/album/4242",
    )

    assert len(candidate.media) == 2
    assert [len(medium.tracks) for medium in candidate.media] == [2, 2]
    assert [(title.value, title.language, title.script) for title in candidate.media[0].tracks[0].titles] == [
        ("Opening & Dawn", "en", "Latn"),
        ("始まりと夜明け", "ja", "Jpan"),
    ]
    assert [track.track_number for track in candidate.media[1].tracks] == [1, 2]


def test_detail_parser_preserves_media_titles_numbers_and_durations() -> None:
    candidate = parse_album_detail(
        load_fixture("album_detail.html"),
        source_url="https://vgmdb.net/album/4242",
    )

    assert [(medium.medium_number, medium.title) for medium in candidate.media] == [
        (1, "Sea & Sky"),
        (2, "Bonus Disc"),
    ]
    assert [[track.duration_seconds for track in medium.tracks] for medium in candidate.media] == [
        [181.0, 245.0],
        [120.0, 180.0],
    ]


def test_detail_parser_retains_album_credit_roles_without_assigning_tracks() -> None:
    candidate = parse_album_detail(
        load_fixture("album_detail.html"),
        source_url="https://vgmdb.net/album/4242",
    )

    composers = {track.composers for medium in candidate.media for track in medium.tracks}

    assert composers == {()}
    assert {credit.role: credit.names for credit in candidate.album_credits} == {
        "composer": ("Kei & Co.", "Mika Ono"),
        "arranger": ("An Arranger",),
        "lyricist": ("A Lyricist",),
    }


def test_detail_parser_keeps_missing_optional_values_missing() -> None:
    candidate = parse_album_detail(
        load_fixture("album_missing_fields.html"),
        source_url="https://vgmdb.net/album/4299",
    )

    track = candidate.media[0].tracks[0]

    assert candidate.date is None
    assert candidate.album_artists == ()
    assert candidate.media[0].title is None
    assert track.track_number is None
    assert track.titles == ()
    assert track.artists == ()
    assert track.composers == ()
    assert track.duration_seconds is None


def test_non_zero_search_heading_without_parseable_rows_is_invalid() -> None:
    html = "<html><body><h3>4 album results</h3><div>changed layout</div></body></html>"

    with pytest.raises(ValueError):
        parse_search_results(html)


def test_explicit_zero_result_heading_returns_an_empty_result() -> None:
    html = "<html><body><h3>0 album results</h3></body></html>"

    assert parse_search_results(html) == ()


def test_sparse_media_titles_stay_with_their_following_track_table() -> None:
    candidate = parse_album_detail(
        load_fixture("album_sparse_media.html"),
        source_url="https://vgmdb.net/album/4300",
    )

    assert [(medium.medium_number, medium.title) for medium in candidate.media] == [
        (1, None),
        (2, "Bonus Disc"),
    ]


def test_two_part_duration_allows_more_than_sixty_minutes() -> None:
    candidate = parse_album_detail(
        load_fixture("album_sparse_media.html"),
        source_url="https://vgmdb.net/album/4300",
    )

    assert candidate.media[0].tracks[0].duration_seconds == 4_500.0


def test_language_merge_keeps_row_identity_separate_and_only_fills_missing_duration() -> None:
    html = """
    <h1><span class="albumtitle" lang="en">Parallel tracks</span></h1>
    <div id="tracklist">
      <span lang="en"><table class="role">
        <tr><td></td><td>Opening</td><td class="time"></td></tr>
        <tr><td>1</td><td>Theme</td><td class="time">3:01</td></tr>
      </table></span>
      <span lang="ja"><table class="role">
        <tr><td></td><td>始まり</td><td class="time">0:30</td></tr>
        <tr><td>1</td><td>主題</td><td class="time">2:00</td></tr>
      </table></span>
    </div>
    """
    candidate = parse_album_detail(html, source_url="https://vgmdb.net/album/4300")

    assert len(candidate.media) == 1
    medium = candidate.media[0]

    # An unknown first row and source track one occupy separate identities.
    # Later languages fill absent duration evidence without replacing the first
    # known duration or changing the first view's track and title order.
    assert [track.track_number for track in medium.tracks] == [None, 1]
    assert [[title.value for title in track.titles] for track in medium.tracks] == [
        ["Opening", "始まり"],
        ["Theme", "主題"],
    ]
    assert [track.duration_seconds for track in medium.tracks] == [30.0, 181.0]
    assert medium.tracks_complete is False


def test_repeated_printed_number_keeps_distinct_tracks_across_language_views() -> None:
    html = load_fixture("album_detail.html").replace('class="label">02</span>', 'class="label">01</span>')
    tracks = parse_album_detail(html, source_url="https://vgmdb.net/album/4242").media[0].tracks

    assert [track.printed_number for track in tracks] == ["01", "01"]
    assert [track.duration_seconds for track in tracks] == [181.0, 245.0]
    assert [[title.language for title in track.titles] for track in tracks] == [["en", "ja"], ["en", "ja"]]


def test_partial_translation_cannot_identify_which_repeated_number_it_describes() -> None:
    html = """
    <h1><span class="albumtitle">Album</span></h1><div id="tracklist">
    <span lang="ja"><table class="role"><tr><td>1</td><td>Incomplete translation</td></tr></table></span>
    <span lang="en"><table class="role"><tr><td>1</td><td>Intro</td></tr>
      <tr><td>1</td><td>Finale</td></tr></table></span></div>
    """
    tracks = parse_album_detail(html, source_url="https://vgmdb.net/album/42").media[0].tracks
    assert [[title.value for title in track.titles] for track in tracks] == [["Intro"], ["Finale"]]


@pytest.mark.parametrize("shorter_first", [False, True])
def test_partial_translation_uses_printed_side_label_instead_of_row(shorter_first: bool) -> None:
    full = """<span lang="en"><table class="role">
      <tr><td>A1</td><td>Intro</td><td class="time">2:00</td></tr>
      <tr><td>B1</td><td>Finale</td><td class="time">4:00</td></tr></table></span>"""
    partial = """<span lang="ja"><table class="role">
      <tr><td>B1</td><td>終曲</td><td class="time">4:00</td></tr></table></span>"""
    views = partial + full if shorter_first else full + partial
    html = f'<h1><span class="albumtitle">Album</span></h1><div id="tracklist">{views}</div>'

    tracks = parse_album_detail(html, source_url="https://vgmdb.net/album/42").media[0].tracks
    assert [(t.printed_number, {title.value for title in t.titles}, t.duration_seconds) for t in tracks] == [
        ("A1", {"Intro"}, 120), ("B1", {"Finale", "終曲"}, 240),
    ]
    assert all(not track.supports_automatic_numbering for track in tracks)


@pytest.mark.parametrize("first_label", ["A1", ""])
@pytest.mark.parametrize("shorter_first", [False, True])
def test_unnumbered_row_in_a_shorter_translation_cannot_identify_a_track(first_label: str, shorter_first: bool) -> None:
    full = f"""<span lang="en"><table class="role">
      <tr><td>{first_label}</td><td>Intro</td></tr><tr><td>B1</td><td>Finale</td></tr></table></span>"""
    partial = """<span lang="ja"><table class="role"><tr><td></td><td>Unidentified translation</td>
      <td class="time">4:00</td></tr></table></span>"""
    views = partial + full if shorter_first else full + partial
    html = f'<h1><span class="albumtitle">Album</span></h1><div id="tracklist">{views}</div>'

    tracks = parse_album_detail(html, source_url="https://vgmdb.net/album/42").media[0].tracks
    assert [track.printed_number for track in tracks] == [first_label or None, "B1"]
    assert [[title.value for title in track.titles] for track in tracks] == [["Intro"], ["Finale"]]
    assert all(track.duration_seconds is None for track in tracks)


@pytest.mark.parametrize("view_lang,expected_language", [('lang="ja"', "ja"), ("", None)])
def test_missing_language_view_cannot_shift_navigation_labels(view_lang: str, expected_language: str | None) -> None:
    html = f"""<h1><span class="albumtitle">Album</span></h1>
    <ul id="tlnav"><li>English</li><li>Japanese</li></ul>
    <div id="tracklist"><span {view_lang}><table class="role">
    <tr><td>B1</td><td>終曲</td></tr></table></span></div>"""

    title, = parse_album_detail(html, source_url="https://vgmdb.net/album/42").media[0].tracks[0].titles
    assert title.value == "終曲"
    assert title.language == expected_language


@pytest.mark.parametrize("shorter_first", [True, False])
def test_partial_language_views_preserve_relative_order_around_repeated_tracks(shorter_first: bool) -> None:
    repeated = """<span lang="en"><table class="role">
      <tr><td>1</td><td>Intro</td></tr><tr><td>1</td><td>Reprise</td></tr>
      <tr><td>2</td><td>Theme</td></tr></table></span>"""
    sparse = """<span lang="ja"><table class="role">
      <tr><td>1</td><td>Ambiguous translation</td></tr><tr><td>2</td><td>主題</td></tr>
      <tr><td>3</td><td>間奏</td></tr><tr><td>4</td><td>終曲</td></tr></table></span>"""
    views = repeated + sparse if shorter_first else sparse + repeated
    html = f'<h1><span class="albumtitle">Album</span></h1><div id="tracklist">{views}</div>'

    tracks = parse_album_detail(html, source_url="https://vgmdb.net/album/42").media[0].tracks

    assert [track.track_number for track in tracks] == [1, 1, 2, 3, 4]
    assert [{title.value for title in track.titles} for track in tracks] == [
        {"Intro"}, {"Reprise"}, {"Theme", "主題"}, {"間奏"}, {"終曲"},
    ]
