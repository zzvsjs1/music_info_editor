"""Order-preserving local-to-provider track alignment with explainable evidence."""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, cast

from rapidfuzz.fuzz import ratio

from metadata_polisher.domain.matching import ProviderTrack, ReleaseCandidate
from metadata_polisher.domain.media import LocalMediaFile
from metadata_polisher.domain.metadata import FieldReadState, MetadataField, Position
from metadata_polisher.matching.evidence import INCOMPLETE_LISTING_MESSAGE, effective_local_title
from metadata_polisher.matching.normalisation import normalise_for_matching
from metadata_polisher.matching.policy import DEFAULT_MATCHING_POLICY, SCORE_DECIMAL_PLACES, MatchingPolicy
from metadata_polisher.matching.release_scoring import (
    MatchClassification,
    MatchEvidence,
    MatchReasonCode,
    order_local_track_files,
)

# Floating-point path totals need a much smaller comparison tolerance than
# public score precision. This is arithmetic housekeeping, not the policy
# margin that decides whether identities are ambiguous.
_ALIGNMENT_ABSOLUTE_TOLERANCE = 1e-9


# Named indexes distinguish the two coordinate systems throughout alignment.
# Ordering still compares local first, then provider: the existing tie-breaks
# depend on precisely this lexicographic order.
@dataclass(frozen=True, order=True, slots=True)
class _PairIndex:
    local_index: int
    provider_index: int


type _PairIndexes = tuple[_PairIndex, ...]


@dataclass(frozen=True)
class _PairGroup:
    pairs: _PairIndexes


@dataclass(frozen=True)
class _PairCompetition:
    by_local: tuple[_PairGroup, ...]
    by_provider: tuple[_PairGroup, ...]


@dataclass(frozen=True)
class _SegmentCandidates:
    permitted: frozenset[_PairIndex]
    ambiguous_local_indexes: frozenset[int]


@dataclass(frozen=True)
class _AlignmentResult:
    pairs: _PairIndexes
    ambiguous_local_indexes: frozenset[int]


@dataclass(frozen=True)
class _NumberedAnchors:
    pairs: _PairIndexes = ()
    swapped_local_indexes: frozenset[int] = frozenset()
    swapped_provider_indexes: frozenset[int] = frozenset()


_NO_NUMBERED_ANCHORS = _NumberedAnchors()


# The mapper first selects numbered anchors, then aligns the remaining
# ordered sequences with gaps. Every chosen pair retains the evidence used
# to score it, so partial matches can be reviewed without rerunning a search.
class _NumberSource(StrEnum):
    TAG = "tag"
    FILENAME = "filename"


@dataclass(frozen=True)
class _TrackNumber:
    number: int | None
    source: _NumberSource | None


@dataclass(frozen=True)
class _MatchDimension:
    evidence: MatchEvidence
    similarity: float | None
    supports_identity: bool = False
    strong_contradiction: bool = False


@dataclass(frozen=True)
class TrackMapping:
    """One accepted local/provider pair and the metadata positions it implies."""

    local_file_id: str
    provider_track_index: int
    track_position: Position
    disc_position: Position
    score: float
    classification: MatchClassification
    evidence: tuple[MatchEvidence, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.local_file_id, str) or not self.local_file_id:
            raise ValueError("local_file_id must be a non-empty string")

        if type(self.provider_track_index) is not int:
            raise TypeError("provider_track_index must be an integer")

        if self.provider_track_index < 0:
            raise ValueError("provider_track_index cannot be negative")

        if not isinstance(self.track_position, Position):
            raise TypeError("track_position must be Position")

        if not isinstance(self.disc_position, Position):
            raise TypeError("disc_position must be Position")

        if isinstance(self.score, bool) or not isinstance(self.score, (int, float)):
            raise TypeError("score must be a number")

        score = float(self.score)

        if not math.isfinite(score) or not 0.0 <= score <= 100.0:
            raise ValueError("score must be finite and between zero and 100")

        if not isinstance(self.classification, MatchClassification):
            raise TypeError("classification must be MatchClassification")

        object.__setattr__(self, "score", score)
        object.__setattr__(self, "evidence", _typed_tuple("evidence", self.evidence, MatchEvidence))

    @property
    def reason_codes(self) -> tuple[str, ...]:
        """Expose stable codes without requiring callers to parse explanation text."""
        return tuple(item.code for item in self.evidence)


@dataclass(frozen=True)
class TrackMappingResult:
    """Complete partition of local files and one selected provider medium."""

    mappings: tuple[TrackMapping, ...]
    unmatched_local_file_ids: tuple[str, ...]
    unmatched_provider_indexes: tuple[int, ...]
    selected_medium_index: int
    selected_medium_number: int | None
    classification: MatchClassification
    evidence: tuple[MatchEvidence, ...]

    def __post_init__(self) -> None:
        mappings = _typed_tuple("mappings", self.mappings, TrackMapping)
        unmatched_local = _typed_tuple(
            "unmatched_local_file_ids",
            self.unmatched_local_file_ids,
            str,
        )
        unmatched_provider = _typed_tuple(
            "unmatched_provider_indexes",
            self.unmatched_provider_indexes,
            int,
        )

        if any(type(index) is not int for index in unmatched_provider):
            raise TypeError("unmatched_provider_indexes must contain only integer values")

        if type(self.selected_medium_index) is not int:
            raise TypeError("selected_medium_index must be an integer")

        if self.selected_medium_index < 0:
            raise ValueError("selected_medium_index cannot be negative")

        if self.selected_medium_number is not None:
            if type(self.selected_medium_number) is not int:
                raise TypeError("selected_medium_number must be an integer or None")

            if self.selected_medium_number <= 0:
                raise ValueError("selected_medium_number must be greater than zero")

        if not isinstance(self.classification, MatchClassification):
            raise TypeError("classification must be MatchClassification")

        # Mapped and unmatched collections must be disjoint, with no repeated
        # file or track within either collection. Reject double assignments
        # before downstream review can reuse a provider track accidentally.
        mapped_local = tuple(item.local_file_id for item in mappings)
        mapped_provider = tuple(item.provider_track_index for item in mappings)

        if len(mapped_local) != len(set(mapped_local)):
            raise ValueError("mappings contain duplicate local file IDs")

        if len(mapped_provider) != len(set(mapped_provider)):
            raise ValueError("mappings contain duplicate provider track indexes")

        if len(unmatched_local) != len(set(unmatched_local)):
            raise ValueError("unmatched_local_file_ids contains duplicates")

        if len(unmatched_provider) != len(set(unmatched_provider)):
            raise ValueError("unmatched_provider_indexes contains duplicates")

        if set(mapped_local) & set(unmatched_local):
            raise ValueError("mapped and unmatched local files must be disjoint")

        if set(mapped_provider) & set(unmatched_provider):
            raise ValueError("mapped and unmatched provider tracks must be disjoint")

        if any(index < 0 for index in unmatched_provider):
            raise ValueError("unmatched provider indexes cannot be negative")

        object.__setattr__(self, "mappings", mappings)
        object.__setattr__(self, "unmatched_local_file_ids", unmatched_local)
        object.__setattr__(self, "unmatched_provider_indexes", unmatched_provider)
        object.__setattr__(self, "evidence", _typed_tuple("evidence", self.evidence, MatchEvidence))

    @property
    def reason_codes(self) -> tuple[str, ...]:
        """Expose stable overall mapping reason codes for logs and review UI."""
        return tuple(item.code for item in self.evidence)


@dataclass(frozen=True)
class _PairAssessment:
    score: float
    has_substantive_evidence: bool
    strong_contradiction: bool
    supports_identity: bool
    evidence: tuple[MatchEvidence, ...]
    # Compare alternatives only on evidence available for both. Missing
    # observations may change a pair's overall score without resolving identity.
    title_similarity: float | None
    duration_similarity: float | None
    number_similarity: float | None


class _AssessmentRow(Protocol):
    """Read-only indexed evidence, supplied eagerly by tests or lazily below."""

    def __getitem__(self, index: int, /) -> _PairAssessment: ...


type _AssessmentMatrix = Sequence[_AssessmentRow]


@dataclass
class _LazyAssessmentRow:
    """Cache only the pairs inspected during this one mapping operation."""

    local: LocalMediaFile
    providers: tuple[ProviderTrack, ...]
    local_index: int
    local_count: int
    policy: MatchingPolicy
    cache: dict[int, _PairAssessment] = field(default_factory=dict, init=False)

    def __getitem__(self, index: int, /) -> _PairAssessment:
        assessment = self.cache.get(index)

        if assessment is None:
            assessment = _assess_pair(
                self.local,
                self.providers[index],
                local_index=self.local_index,
                provider_index=index,
                local_count=self.local_count,
                provider_count=len(self.providers),
                policy=self.policy,
            )
            self.cache[index] = assessment

        return assessment


# value is the accumulated alignment reward after gap penalties; pairs is
# the complete chosen path of zero-based (local, provider) indexes. Keeping
# the path here also makes equal-score decisions reproducible.
@dataclass(frozen=True)
class _AlignmentState:
    value: float
    pairs: _PairIndexes


def _typed_tuple[T](name: str, values: object, item_type: type[T]) -> tuple[T, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise TypeError(f"{name} must be an ordered sequence")

    copied = tuple(values)

    if any(not isinstance(value, item_type) for value in copied):
        raise TypeError(f"{name} must contain only {item_type.__name__} values")

    return cast(tuple[T, ...], copied)


def _evidence(code: MatchReasonCode, contribution: float, detail: str) -> MatchEvidence:
    return MatchEvidence(code=code, contribution=contribution, detail=detail)


def _normalised_provider_titles(track: ProviderTrack) -> tuple[str, ...]:
    return tuple(normalise_for_matching(title.value) for title in track.titles if title.value.strip())


def _positive_integer(value: object) -> int | None:
    if type(value) is not int or value <= 0:
        return None

    return value


# A PRESENT track tag owns this evidence tier, even if its number is unusable.
# A filename must not silently replace an existing tag during pair assessment.
def _local_number(file: LocalMediaFile) -> _TrackNumber:
    if file.read_result.field_states[MetadataField.TRACK] is FieldReadState.PRESENT:
        return _TrackNumber(number=_positive_integer(file.read_result.metadata.track.number), source=_NumberSource.TAG)

    number = _positive_integer(file.filename_hints.track_number)

    if number is None:
        return _TrackNumber(number=None, source=None)

    return _TrackNumber(number=number, source=_NumberSource.FILENAME)


def _title_dimension(
    local: LocalMediaFile,
    provider: ProviderTrack,
    policy: MatchingPolicy,
) -> _MatchDimension:
    local_title = effective_local_title(local)
    weight = policy.track_mapping.title_weight
    provider_titles = _normalised_provider_titles(provider)

    if local_title is None or not provider_titles:
        return _MatchDimension(
            evidence=_evidence(
                MatchReasonCode.TRACK_TITLE_UNAVAILABLE,
                0.0,
                "A usable local or provider track title is unavailable.",
            ),
            similarity=None,
        )

    # Provider aliases are alternative spellings of this track. Use the best
    # comparison, without averaging a correct title with unrelated translations
    # or changing any original text that may later be proposed.
    local_comparison = normalise_for_matching(local_title)
    similarity = max(ratio(local_comparison, title) for title in provider_titles) / 100.0
    exact = similarity == 1.0
    code = MatchReasonCode.TRACK_TITLE_EXACT if exact else MatchReasonCode.TRACK_TITLE_SIMILARITY

    return _MatchDimension(
        evidence=_evidence(
            code,
            weight * similarity,
            f"Best title similarity is {similarity * 100:.1f}% across {len(provider_titles)} provider variant(s).",
        ),
        similarity=similarity,
        supports_identity=similarity >= policy.track_mapping.minimum_content_title_similarity,
    )


def _duration_similarity(delta: float, policy: MatchingPolicy) -> float:
    close = policy.track_mapping.close_duration_seconds
    large = policy.track_mapping.large_duration_mismatch_seconds

    if delta <= close:
        return 1.0

    if delta >= large:
        return 0.0

    # Between the two tolerances, reduce similarity in a straight line. With
    # the default 3 s and 10 s bounds, a 6.5 s difference is halfway: 0.5.
    # Differences at or below 3 s receive 1; at or above 10 s receive 0.
    return 1.0 - ((delta - close) / (large - close))


def _duration_dimension(
    local: LocalMediaFile,
    provider: ProviderTrack,
    policy: MatchingPolicy,
) -> _MatchDimension:
    local_duration = local.read_result.stream_info.duration_seconds
    provider_duration = provider.duration_seconds
    weight = policy.track_mapping.duration_weight

    if local_duration is None or provider_duration is None:
        return _MatchDimension(
            evidence=_evidence(
                MatchReasonCode.TRACK_DURATION_UNAVAILABLE,
                0.0,
                "A local or provider duration is unavailable, so duration is unknown.",
            ),
            similarity=None,
        )

    delta = abs(local_duration - provider_duration)
    similarity = _duration_similarity(delta, policy)
    large_mismatch = delta >= policy.track_mapping.large_duration_mismatch_seconds

    if large_mismatch:
        code = MatchReasonCode.TRACK_DURATION_LARGE_MISMATCH
    elif delta <= policy.track_mapping.close_duration_seconds:
        code = MatchReasonCode.TRACK_DURATION_CLOSE
    else:
        code = MatchReasonCode.TRACK_DURATION_SIMILARITY

    return _MatchDimension(
        evidence=_evidence(
            code,
            weight * similarity,
            f"Track durations differ by {delta:.3f} seconds.",
        ),
        similarity=similarity,
        supports_identity=similarity == 1.0,
        strong_contradiction=large_mismatch,
    )


def _provider_number(track: ProviderTrack) -> int | None:
    # A catalogue's internal row position is not a printed track identity.
    return track.track_number if track.supports_automatic_numbering else None


def _number_dimension(
    local: LocalMediaFile,
    provider: ProviderTrack,
    policy: MatchingPolicy,
) -> _MatchDimension:
    local_number = _local_number(local)
    provider_number = _provider_number(provider)
    weight = policy.track_mapping.track_number_weight

    if local_number.number is None or provider_number is None:
        return _MatchDimension(
            evidence=_evidence(
                MatchReasonCode.TRACK_NUMBER_UNAVAILABLE,
                0.0,
                "A usable local or provider track number is unavailable.",
            ),
            similarity=None,
        )

    # A filename agreement is discounted because filenames are only hints.
    # A conflicting real tag is a strong contradiction; a conflicting filename
    # lowers the score but does not impose that same confidence restriction.
    agrees = local_number.number == provider_number

    if agrees and local_number.source is _NumberSource.TAG:
        code = MatchReasonCode.TRACK_NUMBER_EXACT_TAG
        similarity = 1.0
    elif agrees:
        code = MatchReasonCode.TRACK_NUMBER_EXACT_FILENAME
        similarity = policy.track_mapping.filename_number_factor
    else:
        code = MatchReasonCode.TRACK_NUMBER_CONFLICT
        similarity = 0.0

    return _MatchDimension(
        evidence=_evidence(
            code,
            weight * similarity,
            f"Local {local_number.source.value if local_number.source is not None else 'unknown'} "
            f"number {local_number.number} "
            f"was compared with provider number {provider_number}.",
        ),
        similarity=similarity,
        strong_contradiction=not agrees and local_number.source is _NumberSource.TAG,
    )


def _position_similarity(
    local_index: int,
    provider_index: int,
    local_count: int,
    provider_count: int,
) -> float:
    # Convert each index to a fraction of its own sequence: first = 0, last = 1.
    # This compares relative position even when a bonus track changes the count.
    # A one-track sequence uses 0 to avoid dividing by zero.
    local_position = local_index / (local_count - 1) if local_count > 1 else 0.0
    provider_position = provider_index / (provider_count - 1) if provider_count > 1 else 0.0

    return max(0.0, 1.0 - abs(local_position - provider_position))


def _assess_pair(
    local: LocalMediaFile,
    provider: ProviderTrack,
    *,
    local_index: int,
    provider_index: int,
    local_count: int,
    provider_count: int,
    policy: MatchingPolicy,
) -> _PairAssessment:
    mapping_policy = policy.track_mapping
    title = _title_dimension(local, provider, policy)
    duration = _duration_dimension(local, provider, policy)
    number = _number_dimension(local, provider, policy)
    position_similarity = _position_similarity(
        local_index,
        provider_index,
        local_count,
        provider_count,
    )
    position_evidence = _evidence(
        MatchReasonCode.TRACK_SEQUENCE_POSITION,
        mapping_policy.sequence_position_weight * position_similarity,
        f"Relative sequence-position agreement is {position_similarity * 100:.1f}%.",
    )

    # None means there is no comparison, not a disagreement. Exclude absent
    # dimensions from both the earned points and the possible points. A known
    # conflict has similarity 0 and still contributes its full possible weight.
    dimensions = (
        (mapping_policy.title_weight, title),
        (mapping_policy.duration_weight, duration),
        (mapping_policy.track_number_weight, number),
    )
    available_weight = sum(weight for weight, dimension in dimensions if dimension.similarity is not None)
    total_weight = available_weight + mapping_policy.sequence_position_weight
    earned = sum(dimension.evidence.contribution for _, dimension in dimensions) + position_evidence.contribution

    return _PairAssessment(
        score=round(100.0 * earned / total_weight, SCORE_DECIMAL_PLACES),
        has_substantive_evidence=available_weight > 0,
        strong_contradiction=duration.strong_contradiction or number.strong_contradiction,
        supports_identity=title.supports_identity or duration.supports_identity,
        evidence=(title.evidence, duration.evidence, number.evidence, position_evidence),
        title_similarity=title.similarity,
        duration_similarity=duration.similarity,
        number_similarity=number.similarity,
    )


# Anchors, ambiguity checks and alignment share one operation-local cache.
# Trusted anchors rule out all crossing pairs before alignment; calculating
# those unused pairs upfront makes even an exact numbered album quadratic.
def _build_assessment_matrix(
    local_files: tuple[LocalMediaFile, ...],
    provider_tracks: tuple[ProviderTrack, ...],
    policy: MatchingPolicy,
) -> _AssessmentMatrix:
    return tuple(
        _LazyAssessmentRow(
            local=local,
            providers=provider_tracks,
            local_index=local_index,
            local_count=len(local_files),
            policy=policy,
        )
        for local_index, local in enumerate(local_files)
    )


def _reachable_tracks(starts: set[int], neighbours: dict[int, set[int]]) -> set[int]:
    reached = set(starts)
    pending = list(starts)
    while pending:
        for other in neighbours.get(pending.pop(), ()):
            if other not in reached:
                reached.add(other)
                pending.append(other)

    return reached


def _disputed_destinations(
    fits: dict[int, dict[int, float | None]], numbered: dict[int, int], *, compare_times: bool,
) -> set[int]:
    # A row currently at i may move to j if its exact title fits there and
    # the measured time is no worse. Title-only comparisons include missing
    # times; differences between known times can also distinguish a repeat.
    choices: dict[int, set[int]] = {}
    better: dict[int, set[int]] = {}
    for source, own in numbered.items():
        options = fits.get(source, {})
        if compare_times:
            difference = options.get(own, math.inf)
            # Unknown timing can complete an exchange supported by another
            # track, but cannot itself provide the required improvement.
            choices[own] = {j for j, delta in options.items()
                            if delta is None or difference is None or delta <= difference}
            improved = {j for j, delta in options.items() if delta is not None and difference is not None
                        and delta < difference}
        else:
            choices[own] = set(options)
            improved = choices[own] if own not in options else set()

        if improved:
            better[own] = improved

    if not better:
        return set()

    predecessors: dict[int, set[int]] = {}
    for i, targets in choices.items():
        for j in targets:
            predecessors.setdefault(j, set()).add(i)

    # A strict improvement can start a reassignment that returns to its own
    # number (a cycle), or reaches an unused destination in a partial album.
    # Keep only the tracks lying on such paths. A one-way alias leading to
    # another occupied number cannot displace a correctly identified track.
    occupied = set(numbered.values())
    disputed: set[int] = set()
    for own, alternatives in better.items():
        if own in disputed:
            continue

        reachable = _reachable_tracks(alternatives, choices)
        endpoints = reachable - occupied
        if own in reachable:
            endpoints.add(own)
        if endpoints:
            disputed.add(own)
            disputed.update(reachable & _reachable_tracks(endpoints, predecessors))

    # A numbered leaf can only exchange with its sole neighbour. If neither
    # direction improves their fit, visiting the leaf and returning would
    # spend the same track twice. Peel such branches off the dispute.
    neighbours = {
        i: ((choices.get(i, set()) | predecessors.get(i, set())) & disputed) - {i} for i in disputed
    }
    leaves = [i for i in occupied & disputed if len(neighbours[i]) == 1]
    while leaves:
        i = leaves.pop()
        if not neighbours[i]:
            continue
        j, = neighbours[i]
        if j not in better.get(i, set()) and i not in better.get(j, set()):
            disputed.remove(i)
            neighbours[j].remove(i)
            if j in occupied and len(neighbours[j]) == 1:
                leaves.append(j)

    return disputed


def _swapped_numbered_tracks(
    numbered_pairs: Sequence[_PairIndex],
    local_files: tuple[LocalMediaFile, ...],
    provider_tracks: tuple[ProviderTrack, ...],
    close_seconds: float,
) -> tuple[set[int], set[int]]:
    local_titles = [normalise_for_matching(effective_local_title(file) or "") for file in local_files]
    local_times = [file.read_result.stream_info.duration_seconds for file in local_files]
    provider_titles = [_normalised_provider_titles(track) for track in provider_tracks]
    provider_times = [track.duration_seconds for track in provider_tracks]
    numbered = {pair.local_index: pair.provider_index for pair in numbered_pairs}

    # No numbered identity can improve upon its own exact title and time.
    # An unknown time supplies no evidence for changing an otherwise exact title.
    if all(local_titles[i] in provider_titles[j] and (
        local_times[i] is None or provider_times[j] is None or local_times[i] == provider_times[j]
    ) for i, j in numbered.items()):
        return set(), set()

    by_title: dict[str, set[int]] = {}
    for j, variants in enumerate(provider_titles):
        for title in variants:
            by_title.setdefault(title, set()).add(j)

    local_fits: dict[int, dict[int, float | None]] = {}
    provider_fits: dict[int, dict[int, float | None]] = {}
    for i, (title, seconds) in enumerate(zip(local_titles, local_times, strict=True)):
        for j in by_title.get(title, ()):
            provider_time = provider_times[j]
            difference = abs(seconds - provider_time) if seconds is not None and provider_time is not None else None
            if difference is None or difference <= close_seconds:
                local_fits.setdefault(i, {})[j] = difference
                provider_fits.setdefault(j, {})[i] = difference

    reverse = {j: i for i, j in numbered.items()}
    local: set[int] = set()
    provider: set[int] = set()
    for compare_times in (False, True):
        provider.update(_disputed_destinations(local_fits, numbered, compare_times=compare_times))
        local.update(_disputed_destinations(provider_fits, reverse, compare_times=compare_times))

    # Preserve both endpoints of every challenged number for manual review.
    for i, j in numbered.items():
        if i in local or j in provider:
            local.add(i)
            provider.add(j)

    return local, provider


def _numbered_anchors(
    local_files: tuple[LocalMediaFile, ...],
    provider_tracks: tuple[ProviderTrack, ...],
    assessments: _AssessmentMatrix,
    policy: MatchingPolicy,
) -> _NumberedAnchors:
    local_numbers = tuple(_local_number(file) for file in local_files)
    provider_numbers = tuple(_provider_number(track) for track in provider_tracks)
    local_number_counts = Counter(item.number for item in local_numbers)
    provider_number_counts = Counter(provider_numbers)
    provider_indexes = {number: index for index, number in enumerate(provider_numbers)}
    numbered_pairs: list[_PairIndex] = []

    for local_index, local_number in enumerate(local_numbers):
        if local_number.number is None or local_number.source is None:
            continue

        # Repeated numbers cannot identify an anchor uniquely on either side.
        # They remain available to the later sequence alignment instead.
        if local_number_counts[local_number.number] != 1:
            continue

        if provider_number_counts[local_number.number] != 1:
            continue

        provider_index = provider_indexes[local_number.number]
        numbered_pairs.append(_PairIndex(local_index=local_index, provider_index=provider_index))

    # Inspect both sides of a swap before applying the HIGH threshold: even
    # a lower-scoring numbered pair can contradict its would-be anchor.
    swapped_local, swapped_provider = _swapped_numbered_tracks(
        numbered_pairs, local_files, provider_tracks, policy.track_mapping.close_duration_seconds,
    )
    candidates = tuple(
        pair for pair in numbered_pairs
        if pair.local_index not in swapped_local
        and _has_high_content_confidence(assessments[pair.local_index][pair.provider_index], policy)
    )
    return _NumberedAnchors(
        pairs=_select_anchor_chain(candidates),
        swapped_local_indexes=frozenset(swapped_local),
        swapped_provider_indexes=frozenset(swapped_provider),
    )


def _select_anchor_chain(candidates: _PairIndexes) -> _PairIndexes:
    if not candidates:
        return ()

    # Choose a longest increasing chain of candidate anchors. Both indexes
    # must increase, so two anchors can never force the later alignment to cross.
    # For each candidate, retain the best chain ending at that candidate.
    ordered = tuple(sorted(candidates))

    # When every anchor already follows both sequences, the entire sequence
    # is the unique longest chain. Avoid building every shorter prefix merely
    # to rediscover it; crossing or repeated indexes still use the same solver.
    if all(
        left.local_index < right.local_index and left.provider_index < right.provider_index
        for left, right in zip(ordered, ordered[1:], strict=False)
    ):
        return ordered

    best_ending: list[_PairIndexes] = []

    for candidate in ordered:
        earlier_chains = tuple(
            chain
            for chain in best_ending
            if chain[-1].local_index < candidate.local_index and chain[-1].provider_index < candidate.provider_index
        )
        prefix = max(earlier_chains, key=lambda chain: (len(chain), tuple(reversed(chain))), default=())
        best_ending.append((*prefix, candidate))

    # More anchors win. Equal lengths use the lexicographically largest
    # reversed chain: compare final pairs first, then work backwards. This
    # deterministic anchor tie-break differs from the alignment tie-break.
    return max(best_ending, key=lambda chain: (len(chain), tuple(reversed(chain))))


def _is_eligible_pair(assessment: _PairAssessment, policy: MatchingPolicy) -> bool:
    """Keep the existing score floor for useful, possibly reviewable pairs."""
    return (
        assessment.has_substantive_evidence
        and assessment.score >= policy.track_mapping.minimum_pair_score
    )


def _has_high_content_confidence(assessment: _PairAssessment, policy: MatchingPolicy) -> bool:
    """Check the shared content gate; ambiguity is resolved separately."""
    return (assessment.score >= policy.track_mapping.high_pair_score
            and assessment.supports_identity and not assessment.strong_contradiction)


def _clearly_preferred(
    first: _PairAssessment,
    second: _PairAssessment,
    policy: MatchingPolicy,
) -> bool:
    """Require discriminating observations, rather than extra observations."""
    # A known large duration/tag contradiction is different from missing
    # metadata. Keep that distinction even if the conflicting dimension is
    # unavailable for the other candidate and so cannot be compared below.
    if first.strong_contradiction != second.strong_contradiction:
        return not first.strong_contradiction

    mapping_policy = policy.track_mapping
    shared_weight = 0.0
    weighted_difference = 0.0
    for weight, left, right in (
        (mapping_policy.title_weight, first.title_similarity, second.title_similarity),
        (mapping_policy.duration_weight, first.duration_similarity, second.duration_similarity),
        (mapping_policy.track_number_weight, first.number_similarity, second.number_similarity),
    ):
        if left is not None and right is not None:
            shared_weight += weight
            weighted_difference += weight * (left - right)

    # Position and one-sided observations cannot distinguish competing tracks.
    return shared_weight > 0 and 100.0 * weighted_difference / shared_weight > mapping_policy.ambiguity_margin


def _preferred_pair(
    candidates: _PairIndexes,
    assessments: _AssessmentMatrix,
    policy: MatchingPolicy,
) -> _PairIndex | None:
    # A winner must beat every alternative using shared evidence. Sorting
    # by ordinary scores would reintroduce differences caused by missing
    # dimensions, and comparing only two rows can overlook a third rival.
    for candidate in candidates:
        assessment = assessments[candidate.local_index][candidate.provider_index]
        alternatives = (other for other in candidates if other != candidate)

        if all(
            _clearly_preferred(assessment, assessments[other.local_index][other.provider_index], policy)
            for other in alternatives
        ):
            return candidate

    return None


def _order_compatible(first: _PairIndex, second: _PairIndex) -> bool:
    if first == second:
        return True

    if first.local_index == second.local_index or first.provider_index == second.provider_index:
        return False

    # A pair lies before its neighbour on both sides or after it on both.
    # Equal rows/columns above would reuse a track; opposite order crosses it.
    return (first.local_index < second.local_index) == (first.provider_index < second.provider_index)


def _competition_groups(
    pairs: _PairIndexes,
) -> _PairCompetition:
    """Index candidates once for the two directions of identity competition."""
    rows: dict[int, list[_PairIndex]] = {}
    columns: dict[int, list[_PairIndex]] = {}

    for pair in pairs:
        rows.setdefault(pair.local_index, []).append(pair)
        columns.setdefault(pair.provider_index, []).append(pair)

    return _PairCompetition(
        by_local=tuple(_PairGroup(pairs=tuple(group)) for group in rows.values()),
        by_provider=tuple(_PairGroup(pairs=tuple(group)) for group in columns.values()),
    )


def _segment_candidates(
    assessments: _AssessmentMatrix,
    *,
    local_start: int,
    local_end: int,
    provider_start: int,
    provider_end: int,
    policy: MatchingPolicy,
    anchors: _NumberedAnchors = _NO_NUMBERED_ANCHORS,
) -> _SegmentCandidates:
    candidates: list[_PairIndex] = []

    for local_index in range(local_start, local_end):
        local_is_swapped = local_index in anchors.swapped_local_indexes
        for provider_index in range(provider_start, provider_end):
            # Either side of a numbered swap may still need a suggestion.
            # Keep both sides within the dispute so an unrelated file cannot
            # take its performer, or lose its own track to a disputed file.
            if local_is_swapped != (provider_index in anchors.swapped_provider_indexes):
                continue

            if _is_eligible_pair(assessments[local_index][provider_index], policy):
                candidates.append(_PairIndex(local_index=local_index, provider_index=provider_index))

    plausible = tuple(candidates)
    competition = _competition_groups(plausible)
    row_preferences = {_preferred_pair(group.pairs, assessments, policy) for group in competition.by_local}
    column_preferences = {_preferred_pair(group.pairs, assessments, policy) for group in competition.by_provider}
    neighbours = tuple(
        pair
        for pair in plausible
        if pair in row_preferences
        and pair in column_preferences
        and pair.local_index not in anchors.swapped_local_indexes
        and _has_high_content_confidence(assessments[pair.local_index][pair.provider_index], policy)
    )

    # A mutually preferred pair can constrain sequence order only if it does
    # not cross another such pair. Crossing favourites still identify their
    # endpoints: assigning either endpoint to a weaker positional alternative
    # could transfer another track's credits with high confidence.
    compatible_neighbours = tuple(
        pair
        for pair in neighbours
        if all(_order_compatible(pair, other) for other in neighbours)
    )

    crossing = frozenset(neighbours).difference(compatible_neighbours)
    crossing_locals = frozenset(pair.local_index for pair in crossing)
    crossing_providers = frozenset(pair.provider_index for pair in crossing)
    feasible = tuple(
        pair
        for pair in plausible
        if (pair in crossing or
            (pair.local_index not in crossing_locals and pair.provider_index not in crossing_providers))
        and all(_order_compatible(pair, neighbour) for neighbour in compatible_neighbours)
    )
    tied = _ambiguous_from_pairs(assessments, feasible, policy)
    return _SegmentCandidates(
        permitted=frozenset(pair for pair in feasible if pair.local_index not in tied),
        ambiguous_local_indexes=tied | crossing_locals,
    )


def _ambiguous_from_pairs(
    assessments: _AssessmentMatrix,
    feasible: _PairIndexes,
    policy: MatchingPolicy,
) -> frozenset[int]:
    ambiguous: set[int] = set()

    # Check both directions. A local with two possible provider tracks and
    # two locals sharing one possible provider track are both identity ties.
    # Restricting this to the current anchor segment and supported neighbours
    # preserves valid partial mappings on either side of a known track.
    competition = _competition_groups(feasible)

    for group in (*competition.by_local, *competition.by_provider):
        candidates = group.pairs

        if len(candidates) < 2:
            continue

        if _preferred_pair(candidates, assessments, policy) is None:
            ambiguous.update(pair.local_index for pair in candidates)

    return frozenset(ambiguous)


# Prefer the greatest accumulated reward. Treat nearly equal float totals
# as tied, then prefer more accepted pairs and finally the lexicographically
# smallest pair sequence. This final rule makes repeated runs choose alike.
def _better_state(*states: _AlignmentState) -> _AlignmentState:
    best_value = max(state.value for state in states)
    tied = tuple(
        state
        for state in states
        if math.isclose(state.value, best_value, abs_tol=_ALIGNMENT_ABSOLUTE_TOLERANCE)
    )
    greatest_count = max(len(state.pairs) for state in tied)
    finalists = tuple(state for state in tied if len(state.pairs) == greatest_count)

    return min(finalists, key=lambda state: state.pairs)


def _align_segment(
    assessments: _AssessmentMatrix,
    *,
    local_start: int,
    local_end: int,
    provider_start: int,
    provider_end: int,
    policy: MatchingPolicy,
    anchors: _NumberedAnchors = _NO_NUMBERED_ANCHORS,
) -> _AlignmentResult:
    local_count = local_end - local_start
    provider_count = provider_end - provider_start
    gap = policy.track_mapping.gap_penalty
    segment = _segment_candidates(
        assessments,
        local_start=local_start,
        local_end=local_end,
        provider_start=provider_start,
        provider_end=provider_end,
        policy=policy,
        anchors=anchors,
    )
    ambiguous = segment.ambiguous_local_indexes
    permitted_pairs = segment.permitted

    # With no permitted matches, every possible path only skips tracks.
    # Its private reward cannot affect the returned empty path or ambiguity.
    if not permitted_pairs:
        return _AlignmentResult(pairs=(), ambiguous_local_indexes=ambiguous)

    # table[i][j] describes only the first i local and first j provider tracks
    # in this segment. Row/column zero represent empty prefixes; therefore the
    # table has one extra row and column beyond the number of tracks.
    table = [
        [_AlignmentState(value=0.0, pairs=()) for _provider in range(provider_count + 1)]
        for _local in range(local_count + 1)
    ]

    # Matching any non-empty prefix against an empty one requires a gap for
    # every track. For two skipped tracks at the default penalty 4, the initial
    # value is -8. These boundary values let the same recurrence handle edges.
    for local_offset in range(1, local_count + 1):
        table[local_offset][0] = _AlignmentState(value=-gap * local_offset, pairs=())

    for provider_offset in range(1, provider_count + 1):
        table[0][provider_offset] = _AlignmentState(value=-gap * provider_offset, pairs=())

    # D[i,j] is the best explanation for the first i local and j provider
    # tracks. It is the maximum of a local gap, a provider gap, or a permitted
    # pair added to D[i-1,j-1]. This recurrence intentionally forbids crossings:
    # every accepted pair extends prefixes in the same order on both sides.
    for local_offset in range(1, local_count + 1):
        for provider_offset in range(1, provider_count + 1):
            local_index = local_start + local_offset - 1
            provider_index = provider_start + provider_offset - 1
            local_gap_state = table[local_offset - 1][provider_offset]
            provider_gap_state = table[local_offset][provider_offset - 1]

            # An upward move skips one local file; a leftward move skips one
            # provider track. In both cases retain the previous accepted pairs
            # and subtract one gap penalty.
            candidates = (
                _AlignmentState(local_gap_state.value - gap, local_gap_state.pairs),
                _AlignmentState(provider_gap_state.value - gap, provider_gap_state.pairs),
            )
            assessment = assessments[local_index][provider_index]

            pair = _PairIndex(local_index=local_index, provider_index=provider_index)
            pair_is_allowed = pair in permitted_pairs

            if pair_is_allowed:
                previous = table[local_offset - 1][provider_offset - 1]

                # A diagonal move consumes one track on each side. Only evidence
                # above the minimum earns extra reward: score 85 at minimum 65
                # adds 20. Even a zero-reward permitted pair avoids two gaps.
                reward = assessment.score - policy.track_mapping.minimum_pair_score
                pair_state = _AlignmentState(
                    value=previous.value + reward,
                    pairs=(*previous.pairs, pair),
                )
                table[local_offset][provider_offset] = _better_state(*candidates, pair_state)
            else:
                table[local_offset][provider_offset] = _better_state(*candidates)

    return _AlignmentResult(pairs=table[local_count][provider_count].pairs, ambiguous_local_indexes=ambiguous)


def _align_around_anchors(
    assessments: _AssessmentMatrix,
    anchors: _NumberedAnchors,
    *,
    local_count: int,
    provider_count: int,
    policy: MatchingPolicy,
) -> _AlignmentResult:
    pairs: list[_PairIndex] = []
    ambiguous = set(anchors.swapped_local_indexes)
    previous_local = -1
    previous_provider = -1

    # Solve only the open intervals between trusted anchors, then append the
    # anchor itself. The final artificial endpoint flushes the trailing segment
    # without creating a fictitious match beyond either sequence.
    endpoint = _PairIndex(local_index=local_count, provider_index=provider_count)

    for anchor in (*anchors.pairs, endpoint):
        segment = _align_segment(
            assessments,
            local_start=previous_local + 1,
            local_end=anchor.local_index,
            provider_start=previous_provider + 1,
            provider_end=anchor.provider_index,
            policy=policy,
            anchors=anchors,
        )
        pairs.extend(segment.pairs)
        ambiguous.update(segment.ambiguous_local_indexes)

        if anchor.local_index < local_count:
            pairs.append(anchor)

        previous_local = anchor.local_index
        previous_provider = anchor.provider_index

    return _AlignmentResult(pairs=tuple(pairs), ambiguous_local_indexes=frozenset(ambiguous))


# Accepted pairs below HIGH, or with strong contradictions, stay reviewable.
# Contradictions cap confidence here rather than deleting useful partial
# results from the alignment.
def _mapping_classification(
    assessment: _PairAssessment, policy: MatchingPolicy, *, order_conflict: bool,
) -> MatchClassification:
    if not order_conflict and _has_high_content_confidence(assessment, policy):
        return MatchClassification.HIGH

    return MatchClassification.REVIEW


def _mapping_evidence(
    assessment: _PairAssessment, *, order_conflict: bool, numbered_swap: bool,
) -> tuple[MatchEvidence, ...]:
    if order_conflict:
        detail = (
            "The available titles and durations support a different numbered assignment. "
            "Check the assignments together in Map tracks."
            if numbered_swap else
            "Supported track identities cross in sequence order. Check this assignment in Map tracks."
        )
        return (*assessment.evidence, _evidence(
            MatchReasonCode.TRACK_MAPPING_AMBIGUOUS, 0.0, detail,
        ))

    if assessment.supports_identity:
        return assessment.evidence

    # Keep the numerical suggestion visible while explaining why even score
    # 100 cannot establish content identity from a number and a row position.
    return (
        *assessment.evidence,
        _evidence(
            MatchReasonCode.TRACK_CONTENT_SUPPORT_INSUFFICIENT,
            0.0,
            "No sufficiently similar title or close duration independently supports "
            "this track identity; numbering and position alone require review.",
        ),
    )


def classify_mapping_summary(
    mappings: Sequence[TrackMapping],
    *,
    complete: bool,
    listing_complete: bool,
    ambiguous: bool = False,
) -> MatchClassification:
    """Share visible-row and listing confidence rules with manual review.

    A manually approved pair may be HIGH independently of automatic evidence.
    Neither manual approval nor complete supplied-row coverage proves that an
    incomplete provider response contains every track or medium.
    """
    if not mappings:
        return MatchClassification.REVIEW if ambiguous else MatchClassification.LOW

    all_pairs_high = all(item.classification is MatchClassification.HIGH for item in mappings)

    if complete and listing_complete and all_pairs_high and not ambiguous:
        return MatchClassification.HIGH

    return MatchClassification.REVIEW


def _summary_evidence(
    mappings: tuple[TrackMapping, ...],
    unmatched_local: tuple[str, ...],
    unmatched_provider: tuple[int, ...],
    ambiguous: frozenset[int],
    *,
    listing_complete: bool,
) -> tuple[MatchEvidence, ...]:
    ambiguity_evidence: tuple[MatchEvidence, ...]

    if ambiguous:
        ambiguity_evidence = (
            _evidence(
                MatchReasonCode.TRACK_MAPPING_AMBIGUOUS,
                0.0,
                f"Files with uncertain track assignments: {len(ambiguous)}. Check them in Map tracks.",
            ),
        )
    else:
        ambiguity_evidence = ()

    if mappings and not unmatched_local and not unmatched_provider:
        status = _evidence(
            MatchReasonCode.TRACK_MAPPING_COMPLETE,
            0.0,
            f"Matched all {len(mappings)} files to the listed tracks.",
        )
    elif mappings:
        status = _evidence(
            MatchReasonCode.TRACK_MAPPING_PARTIAL,
            0.0,
            f"Matched pairs: {len(mappings)}. Unmatched files: {len(unmatched_local)}. "
            f"Unmatched provider tracks: {len(unmatched_provider)}. Check the assignments in Map tracks.",
        )
    else:
        status = _evidence(
            MatchReasonCode.TRACK_MAPPING_INSUFFICIENT_EVIDENCE,
            0.0,
            "The app could not match any file to a track automatically. Use Map tracks to assign them.",
        )

    if listing_complete:
        return (*ambiguity_evidence, status)

    # Complete alignment of supplied rows is useful coverage information,
    # while listing completeness is a separate provider contract. Keep both
    # reasons and leave unknown totals to the domain's position projections.
    return (
        *ambiguity_evidence,
        status,
        _evidence(
            MatchReasonCode.PROVIDER_LIST_INCOMPLETE,
            0.0,
            INCOMPLETE_LISTING_MESSAGE,
        ),
    )


def map_tracks(
    local_files: Sequence[LocalMediaFile],
    release: ReleaseCandidate,
    *,
    selected_medium_index: int,
    policy: MatchingPolicy = DEFAULT_MATCHING_POLICY,
) -> TrackMappingResult:
    """Map local files to one medium without flattening release disc boundaries."""
    locals_tuple = _typed_tuple("local_files", local_files, LocalMediaFile)

    if not isinstance(release, ReleaseCandidate):
        raise TypeError("release must be ReleaseCandidate")

    if type(selected_medium_index) is not int:
        raise TypeError("selected_medium_index must be an integer")

    if not 0 <= selected_medium_index < len(release.media):
        raise IndexError("selected_medium_index is outside release media")

    if not isinstance(policy, MatchingPolicy):
        raise TypeError("policy must be MatchingPolicy")

    local_ids = tuple(file.file_id for file in locals_tuple)

    if len(local_ids) != len(set(local_ids)):
        raise ValueError("duplicate local file IDs are not allowed")

    # Alignment preserves album sequence, which reliable numbering establishes
    # more accurately than path sorting such as 1.flac, 10.flac, 2.flac. Sharing
    # the scorer's order policy also keeps release and track explanations aligned.
    ordered = order_local_track_files(locals_tuple)
    locals_tuple = ordered.files
    medium = release.media[selected_medium_index]
    assessments = _build_assessment_matrix(locals_tuple, medium.tracks, policy)
    anchors = _numbered_anchors(locals_tuple, medium.tracks, assessments, policy)
    alignment = _align_around_anchors(
        assessments,
        anchors,
        local_count=len(locals_tuple),
        provider_count=len(medium.tracks),
        policy=policy,
    )

    # Translate alignment indexes back to stable file identities and source
    # positions. Medium/release helpers supply trustworthy numbering and totals;
    # a list index alone is never promoted into a tag value.
    mappings = tuple(
        TrackMapping(
            local_file_id=locals_tuple[pair.local_index].file_id,
            provider_track_index=pair.provider_index,
            track_position=medium.track_position(pair.provider_index),
            disc_position=release.disc_position(selected_medium_index),
            score=assessments[pair.local_index][pair.provider_index].score,
            classification=_mapping_classification(
                assessments[pair.local_index][pair.provider_index],
                policy, order_conflict=pair.local_index in alignment.ambiguous_local_indexes,
            ),
            evidence=_mapping_evidence(
                assessments[pair.local_index][pair.provider_index],
                order_conflict=pair.local_index in alignment.ambiguous_local_indexes,
                numbered_swap=pair.local_index in anchors.swapped_local_indexes,
            ),
        )
        for pair in alignment.pairs
    )

    # Take each complement independently: a missing local file and an extra
    # provider bonus track are different unresolved items and both stay visible.
    mapped_local_indexes = {pair.local_index for pair in alignment.pairs}
    mapped_provider_indexes = {pair.provider_index for pair in alignment.pairs}
    unmatched_local = tuple(
        file.file_id
        for index, file in enumerate(locals_tuple)
        if index not in mapped_local_indexes
    )
    unmatched_provider = tuple(
        index
        for index in range(len(medium.tracks))
        if index not in mapped_provider_indexes
    )
    listing_complete = medium.tracks_complete and release.media_complete
    evidence = _summary_evidence(
        mappings,
        unmatched_local,
        unmatched_provider,
        alignment.ambiguous_local_indexes,
        listing_complete=listing_complete,
    )

    if ordered.notice is not None:
        evidence = (MatchEvidence(ordered.notice.code, 0.0, ordered.notice.detail), *evidence)

    classification = classify_mapping_summary(
        mappings,
        complete=not unmatched_local and not unmatched_provider,
        listing_complete=listing_complete,
        ambiguous=bool(alignment.ambiguous_local_indexes),
    )

    return TrackMappingResult(
        mappings=mappings,
        unmatched_local_file_ids=unmatched_local,
        unmatched_provider_indexes=unmatched_provider,
        selected_medium_index=selected_medium_index,
        selected_medium_number=medium.medium_number,
        classification=classification,
        evidence=evidence,
    )
