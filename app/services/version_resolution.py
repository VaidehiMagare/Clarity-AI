"""Resolve applicable document versions for time-aware retrieval."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from uuid import UUID

from app.models import DocumentUpdateType


class VersionMode(StrEnum):
    """Supported document retrieval modes."""

    CURRENT = "CURRENT"
    AS_OF = "AS_OF"
    COMPARE = "COMPARE"


@dataclass(frozen=True, slots=True)
class VersionCandidate:
    """Version metadata required for document selection."""

    document_id: UUID
    family_id: UUID
    version_number: int
    update_type: DocumentUpdateType
    effective_from: date
    effective_to: date | None = None


class VersionResolutionError(ValueError):
    """Raised when version information is invalid."""


def validate_version_family(
    versions: Sequence[VersionCandidate],
) -> None:
    """Validate one complete document version family."""

    if not versions:
        return

    family_ids = {
        version.family_id
        for version in versions
    }

    if len(family_ids) != 1:
        raise VersionResolutionError(
            "All versions must belong to the same family."
        )

    document_ids = [
        version.document_id
        for version in versions
    ]

    if len(set(document_ids)) != len(document_ids):
        raise VersionResolutionError(
            "A document cannot represent multiple versions."
        )

    ordered = sorted(
        versions,
        key=lambda version: version.version_number,
    )

    previous_date = None

    for expected_number, version in enumerate(
        ordered,
        start=1,
    ):

        if version.version_number != expected_number:
            raise VersionResolutionError(
                "Version numbers must be consecutive."
            )

        if expected_number == 1:
            if version.update_type != DocumentUpdateType.ORIGINAL:
                raise VersionResolutionError(
                    "The first version must be ORIGINAL."
                )

        elif version.update_type not in (
            DocumentUpdateType.REPLACEMENT,
            DocumentUpdateType.AMENDMENT,
        ):
            raise VersionResolutionError(
                "Later versions must be replacements or amendments."
            )

        if (
            version.effective_to is not None
            and version.effective_to < version.effective_from
        ):
            raise VersionResolutionError(
                "Invalid effective date range."
            )

        if (
            previous_date is not None
            and version.effective_from < previous_date
        ):
            raise VersionResolutionError(
                "A newer version cannot start before its predecessor."
            )

        previous_date = version.effective_from


def resolve_document_versions(
    versions: Sequence[VersionCandidate],
    mode: VersionMode = VersionMode.CURRENT,
    as_of: date | None = None,
    comparison_start: date | None = None,
    comparison_end: date | None = None,
    today: date | None = None,
) -> list[VersionCandidate]:
    """Select applicable versions from one complete document family."""

    try:
        mode = VersionMode(mode)

    except (TypeError, ValueError) as exc:
        raise VersionResolutionError(
            "Unsupported version mode."
        ) from exc

    validate_version_family(versions)

    ordered = sorted(
        versions,
        key=lambda version: version.version_number,
    )

    # Historical comparison includes every version applicable
    # during at least part of the requested date range.
    if mode == VersionMode.COMPARE:

        if as_of is not None:
            raise VersionResolutionError(
                "Comparison mode does not accept an as-of date."
            )

        if (
            comparison_start is not None
            and comparison_end is not None
            and comparison_start > comparison_end
        ):
            raise VersionResolutionError(
                "Invalid comparison date range."
            )

        selected = []

        for index, version in enumerate(ordered):

            if (
                comparison_end is not None
                and version.effective_from > comparison_end
            ):
                continue

            if comparison_start is not None:

                if (
                    version.effective_to is not None
                    and version.effective_to < comparison_start
                ):
                    continue

                # A later full replacement supersedes earlier
                # versions from its effective date onward.
                superseded = any(
                    later.update_type
                    == DocumentUpdateType.REPLACEMENT
                    and later.effective_from <= comparison_start
                    for later in ordered[index + 1:]
                )

                if superseded:
                    continue

            selected.append(version)

        return selected

    if (
        comparison_start is not None
        or comparison_end is not None
    ):
        raise VersionResolutionError(
            "Comparison dates require comparison mode."
        )

    # Determine the date for current or historical retrieval.
    if mode == VersionMode.AS_OF:

        if as_of is None:
            raise VersionResolutionError(
                "Historical retrieval requires an as-of date."
            )

        reference_date = as_of

    else:

        if as_of is not None:
            raise VersionResolutionError(
                "Use AS_OF mode for a specific date."
            )

        reference_date = today or date.today()

    # Ignore versions that have not become effective.
    applicable = [
        version
        for version in ordered
        if version.effective_from <= reference_date
    ]

    if not applicable:
        return []

    # Locate the latest original or full replacement.
    base_index = max(
        index
        for index, version in enumerate(applicable)
        if version.update_type in (
            DocumentUpdateType.ORIGINAL,
            DocumentUpdateType.REPLACEMENT,
        )
    )

    base = applicable[base_index]

    # An expired replacement must not reactivate an older policy.
    if (
        base.effective_to is not None
        and base.effective_to < reference_date
    ):
        return []

    selected = [base]

    # Include active amendments issued after the latest replacement.
    for version in applicable[base_index + 1:]:

        if version.update_type != DocumentUpdateType.AMENDMENT:
            continue

        if (
            version.effective_to is not None
            and version.effective_to < reference_date
        ):
            continue

        selected.append(version)

    return selected