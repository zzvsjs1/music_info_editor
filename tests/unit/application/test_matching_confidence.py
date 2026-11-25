"""Identity uncertainty must survive the actual lookup-to-review pipeline.

Only the network boundary is replaced. Real immutable models, ranking, mapping,
proposal decisions and ChangeSets expose accidental confidence promotion here.
No writer is constructed, so these checks never submit a disk transaction.
"""

from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from metadata_polisher.application.lookup import LookupService
from metadata_polisher.application.review import set_manual_track_assignment
from metadata_polisher.domain.matching import LocalisedText, ProviderTrack, ReleaseCandidate, ReleaseMedium
from metadata_polisher.domain.media import FilenameHints, LocalMediaFile, MediaReadResult, StreamInfo
from metadata_polisher.domain.metadata import FieldReadState, MetadataField, MetadataSnapshot, Position
from metadata_polisher.domain.review import FieldConfidence, FieldDecisionKind
from metadata_polisher.matching.release_scoring import MatchClassification, MatchReasonCode
from metadata_polisher.matching.track_mapping import map_tracks
from metadata_polisher.providers.base import ProviderCapabilities, RequestContext
from metadata_polisher.providers.coordinator import ProviderCoordinator
from metadata_polisher.scanner.grouping import AlbumGroup, GroupingReason


@dataclass
class NativeFixtureProvider:
    """Replace only the network boundary, retaining real domain and service code."""

    candidate: ReleaseCandidate
    engine_id: str = "fixture"

    def capabilities(self):
        return ProviderCapabilities(True, True, False, True)

    def search_releases(self, _query, _context):
        return (self.candidate,)

    def load_release_media(self, candidate, _context):
        return candidate

    def enrich_release(self, candidate, _context):
        return candidate


def local(index, title, duration, *, number=None):
    metadata = MetadataSnapshot(
        title=title, album="Album", album_artists=("Example Artist",),
        track=Position(number), disc=Position(1), date="2020",
    )
    states = {field: FieldReadState.MISSING for field in MetadataField}

    for field in (MetadataField.ALBUM, MetadataField.ALBUM_ARTISTS, MetadataField.DISC, MetadataField.DATE):
        states[field] = FieldReadState.PRESENT

    if title is not None:
        states[MetadataField.TITLE] = FieldReadState.PRESENT

    if number is not None:
        states[MetadataField.TRACK] = FieldReadState.PRESENT

    return LocalMediaFile(
        Path("synthetic") / f"local-{index}.flac", "flac",
        MediaReadResult(metadata, states, StreamInfo(duration, 44100, 2, 16, "FLAC")),
        FilenameHints(), file_id=f"local-{index}",
    )


def release(titles, durations):
    tracks = tuple(
        ProviderTrack(
            index, (LocalisedText(title, "en", "Latn"),), (f"Performer {index}",), (), duration,
        )
        for index, (title, duration) in enumerate(zip(titles, durations, strict=True), start=1)
    )
    return ReleaseCandidate(
        "fixture", "fixture", "release", (LocalisedText("Album", "en", "Latn"),),
        ("Example Artist",), "2020", (ReleaseMedium(1, None, tracks),), None,
    )


def select(files, candidate):
    group = AlbumGroup("group", tuple(files), "Album", GroupingReason.DIRECTORY_ALBUM_CONSISTENT)
    context = RequestContext("review-reproduction", "auto")
    service = LookupService(ProviderCoordinator((NativeFixtureProvider(candidate),)))
    lookup = service.search_and_rank_group(group, context)
    selected = service.select_candidate_metadata(group, lookup, lookup.release_ranking.identities[0], context)
    return lookup, selected


def repeated_fixture(finding):
    files = (local(1, "Interlude", 60), local(2, "Interlude", 60))

    if finding == "R1":
        candidate = release(("Interlude", "Interlude"), (60, None))
    else:
        candidate = release(("Interlude", "XYZ"), (60, 60))

    return files, candidate


def test_reversed_variations_do_not_default_select_each_others_performers():
    files = (local(1, "Variation A", None), local(2, "Variation B", None))
    lookup, selected = select(files, release(("Variation B", "Variation A"), (None, None)))

    assert lookup.release_ranking.entries[0].result.classification is MatchClassification.HIGH
    assert MatchReasonCode.TRACK_MAPPING_AMBIGUOUS in selected.track_mapping.reason_codes
    for reviewed in selected.reviewed_files:
        artist = next(review for review in reviewed.reviews if review.field is MetadataField.ARTISTS)
        assert artist.decision is not FieldDecisionKind.USE_PROPOSAL
        assert reviewed.change_set.final_metadata.artists == ()


def test_numbered_variations_with_swapped_titles_and_durations_require_performer_review():
    files = (local(1, "Variation A", 100, number=1), local(2, "Variation B", 106, number=2))
    candidate = release(("Variation B", "Variation A"), (106, 100))
    lookup, selected = select(files, candidate)

    assert lookup.release_ranking.entries[0].result.classification is MatchClassification.HIGH
    assert len(selected.reviewed_files) == 2
    for reviewed in selected.reviewed_files:
        artist = next(review for review in reviewed.reviews if review.field is MetadataField.ARTISTS)
        assert artist.decision is FieldDecisionKind.UNRESOLVED
        assert artist.requires_review
        assert reviewed.change_set.final_metadata.artists == ()

    mapping = selected.track_mapping
    assert mapping.classification is MatchClassification.REVIEW
    assert MatchReasonCode.TRACK_MAPPING_AMBIGUOUS in mapping.reason_codes
    assert len(mapping.mappings) == 2
    for pair in mapping.mappings:
        assert pair.classification is MatchClassification.REVIEW
        assert MatchReasonCode.TRACK_MAPPING_AMBIGUOUS in pair.reason_codes


@pytest.mark.parametrize("local_durations,provider_durations,order", [
    ((100.2, 106.2), (106, 100), (1, 0)),
    ((100.2, 106.2), (None, None), (1, 0)),
    ((100, 101, 102), (101, 102, 100), (1, 2, 0)),
])
def test_numbered_content_permutations_do_not_stage_another_tracks_performer(
    local_durations, provider_durations, order,
):
    titles = tuple(f"Variation {letter}" for letter in "ABC"[:len(order)])
    files = tuple(local(i, title, duration, number=i) for i, (title, duration) in enumerate(
        zip(titles, local_durations, strict=True), 1,
    ))
    candidate = release(tuple(titles[i] for i in order), provider_durations)
    lookup, selected = select(files, candidate)

    assert lookup.release_ranking.entries[0].result.classification is MatchClassification.HIGH
    assert MatchReasonCode.TRACK_MAPPING_AMBIGUOUS in selected.track_mapping.reason_codes
    assert all(not file.change_set.final_metadata.artists for file in selected.reviewed_files)


@pytest.mark.parametrize("provider_durations,expected_artists", [
    ((103, 100, 100.2), ((), (), ("Performer 3",))),
    ((100, 103, 100.2), (("Performer 1",), ("Performer 2",), ("Performer 3",))),
])
def test_repeated_titles_with_rounded_times_require_a_reciprocal_improvement(provider_durations, expected_artists):
    # The third track has its own distinct title and an exact-length alias for
    # the first. That one-way alias cannot hide a swap or implicate track 3.
    titles = ("Interlude", "Interlude", "Bonus")
    files = tuple(local(i, title, seconds, number=i) for i, (title, seconds) in
                  enumerate(zip(titles, (100.2, 102.8, 100.2), strict=True), 1))
    candidate = release(titles, provider_durations)
    medium = candidate.media[0]
    first, second, bonus = medium.tracks
    candidate = replace(candidate, media=(replace(medium, tracks=(
        first, second, replace(bonus, titles=(*bonus.titles, *first.titles)),
    )),))
    lookup, selected = select(files, candidate)

    assert lookup.release_ranking.entries[0].result.classification is MatchClassification.HIGH
    assert tuple(file.change_set.final_metadata.artists for file in selected.reviewed_files) == expected_artists


@pytest.mark.parametrize("local_durations", [(100, None), (None, 100)])
def test_one_missing_time_can_complete_a_supported_exchange_without_proving_one(local_durations):
    files = tuple(local(i, "Interlude", seconds, number=i) for i, seconds in enumerate(local_durations, 1))
    candidate = release(("Interlude", "Interlude"), (102, 100))
    _, selected = select(files, candidate)

    expected = ((), ()) if local_durations[0] == 100 else (("Performer 1",), ("Performer 2",))
    assert tuple(file.change_set.final_metadata.artists for file in selected.reviewed_files) == expected


@pytest.mark.parametrize("missing", ["file", "local number", "provider number"])
@pytest.mark.parametrize("swapped", [False, True])
def test_partial_numbering_exposes_the_alternative_before_staging_performers(missing, swapped):
    titles = tuple(f"Variation {letter}" for letter in "ABCDE")
    files = tuple(
        local(i + 1, title, 100.2 + 1.25 * i, number=None if i == 2 and missing == "local number" else i + 1)
        for i, title in enumerate(titles) if i != 2 or missing != "file"
    )
    order = (0, 1, 3, 2, 4) if swapped else tuple(range(5))
    candidate = release(tuple(titles[i] for i in order), tuple(100 + 1.25 * i for i in order))
    if missing == "provider number":
        medium = candidate.media[0]
        tracks = tuple(replace(track, track_number=None) if i == 2 else track for i, track in enumerate(medium.tracks))
        candidate = replace(candidate, media=(replace(medium, tracks=tracks),))

    _, selected = select(files, candidate)
    mapping = selected.track_mapping
    assert (MatchReasonCode.TRACK_MAPPING_AMBIGUOUS in mapping.reason_codes) == swapped
    high = {pair.local_file_id: order[pair.provider_track_index]
            for pair in mapping.mappings if pair.classification is MatchClassification.HIGH}
    assert all(source == int(file_id.split("-")[1]) - 1 for file_id, source in high.items())
    assert {"local-1", "local-2", "local-5"} <= high.keys()
    if not swapped:
        assert {"local-4"} <= high.keys()

    for file in selected.reviewed_files:
        if swapped and file.file_id in {"local-3", "local-4"}:
            assert file.change_set.final_metadata.artists == ()


def test_partial_folder_with_consistent_tagged_totals_ranks_full_release_before_sampler():
    titles = ("Overture", "Finale")
    files = []
    for number, title in enumerate(titles, 1):
        file = local(number, title, 60 * number, number=number)
        read = file.read_result
        files.append(replace(file, read_result=replace(
            read, metadata=replace(read.metadata, track=Position(number, 12), date=None),
            field_states={**read.field_states, MetadataField.DATE: FieldReadState.MISSING},
        )))

    full_titles = (*titles, *(f"Piece {number}" for number in range(3, 13)))
    full = replace(release(full_titles, tuple(60 * n for n in range(1, 13))), release_id="full")
    sampler = replace(release(titles, (60, 120)), release_id="sampler", date="2023")

    class EditionsProvider(NativeFixtureProvider):
        def search_releases(self, _query, _context):
            return (sampler, full)

    group = AlbumGroup("group", tuple(files), "Album", GroupingReason.DIRECTORY_ALBUM_CONSISTENT)
    context = RequestContext("tagged-total", "auto")
    service = LookupService(ProviderCoordinator((EditionsProvider(full),)))
    lookup = service.search_and_rank_group(group, context)
    first, second = lookup.release_ranking.entries

    assert first.release == full
    assert first.result.classification is MatchClassification.REVIEW
    first_reasons = {item.code for item in first.result.evidence}
    assert MatchReasonCode.TRACK_COUNT_EXACT in first_reasons
    assert MatchReasonCode.TRACK_COMPARISON_PARTIAL in first_reasons
    assert second.release == sampler
    assert second.result.classification is not MatchClassification.HIGH
    assert MatchReasonCode.TRACK_COUNT_CONTRADICTION in {item.code for item in second.result.evidence}
    selected = service.select_candidate_metadata(group, lookup, second.identity, context)
    assert all(file.change_set.final_metadata.date is None for file in selected.reviewed_files)


@pytest.mark.parametrize("extra_local_title,extra_provider_title", [
    ("Variation C", "Finale"),
    ("Finale", "Variation C"),
])
def test_numbered_swap_keeps_unrelated_files_and_provider_tracks_unmatched(extra_local_title, extra_provider_title):
    files = (
        local(1, "Variation A", 100, number=1),
        local(2, "Variation B", 105, number=2),
        local(3, extra_local_title, 105),
    )
    candidate = release(("Variation B", "Variation A", extra_provider_title), (105, 100, 105))
    medium = candidate.media[0]
    tracks = (*medium.tracks[:2], replace(medium.tracks[2], track_number=None))
    candidate = replace(candidate, media=(replace(medium, tracks=tracks),))

    lookup, selected = select(files, candidate)

    assert lookup.release_ranking.entries[0].result.classification is MatchClassification.HIGH
    assert all(reviewed.change_set.final_metadata.artists == () for reviewed in selected.reviewed_files)
    mapping = selected.track_mapping
    assert mapping.unmatched_local_file_ids == ("local-3",)
    assert mapping.unmatched_provider_indexes == (2,)
    assert all(pair.classification is MatchClassification.REVIEW for pair in mapping.mappings)


@pytest.mark.parametrize("finding,score", [("R1", 100), ("R2", 85)])
def test_ambiguous_identity_cannot_default_select_a_missing_performer(finding, score):
    files, candidate = repeated_fixture(finding)
    lookup, selected = select(files, candidate)

    assert lookup.release_ranking.entries[0].result.score == score
    assert lookup.release_ranking.entries[0].result.classification is MatchClassification.HIGH
    assert selected.track_mapping.classification is not MatchClassification.HIGH
    assert len(selected.reviewed_files) == len(files)

    # Either an unresolved association or a retained REVIEW suggestion is safe.
    # A group-level warning alone is insufficient: the field consumer uses the
    # individual pair confidence when selecting a missing value by default.
    for reviewed in selected.reviewed_files:
        artist = next(review for review in reviewed.reviews if review.field is MetadataField.ARTISTS)

        assert artist.decision is not FieldDecisionKind.USE_PROPOSAL
        assert reviewed.change_set.final_metadata.artists == ()
        assert all(proposal.confidence is not FieldConfidence.HIGH for proposal in artist.proposals)

    # The source snapshots remain untouched. This service creates in-memory
    # review state; disk submission belongs to the separate confirmed Apply path.
    assert all(file.read_result.metadata.artists == () for file in files)


def test_number_only_pair_requires_review_even_when_other_tracks_establish_the_release():
    titles = ("Opening", "Middle", "Finale", "Encore")
    files = tuple(local(index, title, 60, number=index) for index, title in enumerate(titles[:3], start=1))
    files += (local(4, None, None, number=4),)
    lookup, selected = select(files, release(titles, (60, 60, 60, 60)))

    assert lookup.release_ranking.entries[0].result.classification is MatchClassification.HIGH
    pair = next(mapping for mapping in selected.track_mapping.mappings if mapping.local_file_id == "local-4")
    assert pair.classification is MatchClassification.REVIEW
    assert pair.score == 100
    title = next(review for review in selected.reviewed_files[3].reviews if review.field is MetadataField.TITLE)
    assert title.decision is FieldDecisionKind.UNRESOLVED
    assert title.requires_review
    assert selected.reviewed_files[3].change_set.final_metadata.title is None


@pytest.mark.parametrize("tracks_complete,media_complete", [(False, True), (True, False), (False, False)])
def test_incomplete_listing_release_cap_protects_default_field_choices(tracks_complete, media_complete):
    candidate = release(("Opening", "Finale"), (60, 120))
    candidate = replace(
        candidate, media=(replace(candidate.media[0], tracks_complete=tracks_complete),),
        media_complete=media_complete,
    )
    files = (local(1, "Opening", 60, number=1), local(2, "Finale", 120, number=2))
    lookup, selected = select(files, candidate)

    assert lookup.release_ranking.entries[0].result.classification is MatchClassification.REVIEW
    assert selected.track_mapping.classification is MatchClassification.REVIEW
    assert MatchReasonCode.PROVIDER_LIST_INCOMPLETE in selected.track_mapping.reason_codes
    assert all(pair.classification is MatchClassification.HIGH for pair in selected.track_mapping.mappings)

    for reviewed in selected.reviewed_files:
        artist = next(review for review in reviewed.reviews if review.field is MetadataField.ARTISTS)
        assert artist.proposals[0].confidence is FieldConfidence.REVIEW
        assert artist.decision is FieldDecisionKind.UNRESOLVED
        assert artist.requires_review

    assert candidate.media[0].track_total == (2 if tracks_complete else None)
    assert candidate.disc_total == (1 if media_complete else None)


@pytest.mark.parametrize("missing_number", [1, 5, 10])
def test_correct_numbered_partial_album_reaches_mapping_without_shifted_duration_conflicts(missing_number):
    titles = tuple("ABCDEFGHIJ")
    durations = tuple(100 + 20 * number for number in range(1, 11))
    candidate = release(titles, durations)
    files = tuple(
        local(number, title, duration, number=number)
        for number, (title, duration) in enumerate(zip(titles, durations, strict=True), start=1)
        if number != missing_number
    )
    lookup, selected = select(files, candidate)
    ranked = lookup.release_ranking.entries[0].result
    reasons = tuple(item.code for item in ranked.evidence)

    # A missing track must still request review, but it cannot make B's real
    # duration contradict A's duration merely by shifting positional zipping.
    assert ranked.classification is MatchClassification.REVIEW
    assert MatchReasonCode.TRACK_COUNT_CONTRADICTION in reasons
    assert MatchReasonCode.DURATION_LARGE_MISMATCH not in reasons
    assert selected.track_mapping.classification is MatchClassification.REVIEW
    assert len(selected.track_mapping.mappings) == 9
    assert selected.track_mapping.unmatched_provider_indexes == (missing_number - 1,)
    assert selected.track_mapping.unmatched_local_file_ids == ()
    assert all(pair.classification is MatchClassification.HIGH for pair in selected.track_mapping.mappings)


@pytest.mark.parametrize("tracks_complete,media_complete", [(False, True), (True, False), (False, False)])
def test_manual_pair_confirmation_does_not_claim_the_provider_listing_is_complete(tracks_complete, media_complete):
    candidate = release(("Opening", "Finale"), (60, 120))
    candidate = replace(
        candidate, media=(replace(candidate.media[0], tracks_complete=tracks_complete),),
        media_complete=media_complete,
    )
    files = (local(1, "Opening", 60, number=1), local(2, "Finale", 120, number=2))
    mapping = map_tracks(files, candidate, selected_medium_index=0)
    confirmed = set_manual_track_assignment(
        files, candidate, mapping, local_file_id=files[0].file_id, provider_track_index=0,
    )

    # Human confirmation resolves the chosen association. It says nothing about
    # rows omitted by the catalogue, so the independent listing warning survives.
    assert confirmed.mappings[0].classification is MatchClassification.HIGH
    assert confirmed.mappings[0].reason_codes == (MatchReasonCode.MANUAL_TRACK_ASSIGNMENT,)
    assert confirmed.classification is MatchClassification.REVIEW
    assert confirmed.reason_codes.count(MatchReasonCode.PROVIDER_LIST_INCOMPLETE) == 1
