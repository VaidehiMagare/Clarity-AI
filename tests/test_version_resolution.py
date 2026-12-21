"""Tests for time-aware document version resolution."""

from dataclasses import replace
from datetime import date
from uuid import uuid4

import pytest

from app.models import DocumentUpdateType
from app.services.version_resolution import (
    VersionCandidate,
    VersionMode,
    VersionResolutionError,
    resolve_document_versions,
)


@pytest.fixture
def policies():
    """Create four years of company policies."""

    family_id = uuid4()

    return [
        VersionCandidate(
            document_id=uuid4(),
            family_id=family_id,
            version_number=number,
            update_type=(
                DocumentUpdateType.ORIGINAL
                if number == 1
                else DocumentUpdateType.REPLACEMENT
            ),
            effective_from=date(year, 1, 1),
        )
        for number, year in enumerate(
            [2024, 2025, 2026, 2027],
            start=1,
        )
    ]


def version_numbers(result):
    return [
        version.version_number
        for version in result
    ]


def test_empty_versions():
    assert resolve_document_versions([]) == []


def test_current_policy(policies):
    result = resolve_document_versions(
        policies,
        today=date(2026, 12, 21),
    )

    assert version_numbers(result) == [3]


def test_historical_policy(policies):
    result = resolve_document_versions(
        policies,
        mode=VersionMode.AS_OF,
        as_of=date(2024, 6, 1),
    )

    assert version_numbers(result) == [1]


def test_previous_year_policy(policies):
    result = resolve_document_versions(
        policies,
        mode=VersionMode.AS_OF,
        as_of=date(2025, 8, 1),
    )

    assert version_numbers(result) == [2]


def test_future_policy_excluded(policies):
    result = resolve_document_versions(
        policies,
        today=date(2026, 12, 31),
    )

    assert 4 not in version_numbers(result)


def test_explicit_future_date(policies):
    result = resolve_document_versions(
        policies,
        mode=VersionMode.AS_OF,
        as_of=date(2027, 2, 1),
    )

    assert version_numbers(result) == [4]


def test_effective_date_boundary(policies):
    result = resolve_document_versions(
        policies,
        today=date(2026, 1, 1),
    )

    assert version_numbers(result) == [3]


def test_day_before_replacement(policies):
    result = resolve_document_versions(
        policies,
        today=date(2025, 12, 31),
    )

    assert version_numbers(result) == [2]


def test_before_original_policy(policies):
    result = resolve_document_versions(
        policies,
        today=date(2023, 12, 31),
    )

    assert result == []


def test_compare_all_versions(policies):
    result = resolve_document_versions(
        policies,
        mode=VersionMode.COMPARE,
    )

    assert version_numbers(result) == [1, 2, 3, 4]


def test_compare_specific_years(policies):
    result = resolve_document_versions(
        policies,
        mode=VersionMode.COMPARE,
        comparison_start=date(2024, 1, 1),
        comparison_end=date(2026, 12, 31),
    )

    assert version_numbers(result) == [1, 2, 3]


def test_compare_recent_years(policies):
    result = resolve_document_versions(
        policies,
        mode=VersionMode.COMPARE,
        comparison_start=date(2025, 1, 1),
        comparison_end=date(2026, 12, 31),
    )

    assert version_numbers(result) == [2, 3]


def test_amendment_preserves_original(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            update_type=DocumentUpdateType.AMENDMENT,
        ),
    ]

    result = resolve_document_versions(
        versions,
        today=date(2025, 6, 1),
    )

    assert version_numbers(result) == [1, 2]


def test_multiple_amendments(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            update_type=DocumentUpdateType.AMENDMENT,
        ),
        replace(
            policies[2],
            update_type=DocumentUpdateType.AMENDMENT,
        ),
    ]

    result = resolve_document_versions(
        versions,
        today=date(2026, 6, 1),
    )

    assert version_numbers(result) == [1, 2, 3]


def test_replacement_supersedes_old_amendments(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            update_type=DocumentUpdateType.AMENDMENT,
        ),
        policies[2],
    ]

    result = resolve_document_versions(
        versions,
        today=date(2026, 6, 1),
    )

    assert version_numbers(result) == [3]


def test_expired_amendment_excluded(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            update_type=DocumentUpdateType.AMENDMENT,
            effective_to=date(2025, 12, 31),
        ),
    ]

    result = resolve_document_versions(
        versions,
        today=date(2026, 1, 1),
    )

    assert version_numbers(result) == [1]


def test_expired_replacement_does_not_restore_old_policy(
    policies,
):
    versions = [
        policies[0],
        replace(
            policies[1],
            effective_to=date(2025, 12, 31),
        ),
    ]

    result = resolve_document_versions(
        versions,
        today=date(2026, 1, 1),
    )

    assert result == []


def test_effective_end_date_inclusive(policies):
    versions = [
        replace(
            policies[0],
            effective_to=date(2024, 12, 31),
        )
    ]

    result = resolve_document_versions(
        versions,
        today=date(2024, 12, 31),
    )

    assert version_numbers(result) == [1]


def test_unsorted_versions(policies):
    result = resolve_document_versions(
        list(reversed(policies)),
        today=date(2026, 6, 1),
    )

    assert version_numbers(result) == [3]


def test_missing_historical_date(policies):
    with pytest.raises(VersionResolutionError):
        resolve_document_versions(
            policies,
            mode=VersionMode.AS_OF,
        )


def test_invalid_comparison_dates(policies):
    with pytest.raises(VersionResolutionError):
        resolve_document_versions(
            policies,
            mode=VersionMode.COMPARE,
            comparison_start=date(2026, 1, 1),
            comparison_end=date(2024, 1, 1),
        )


def test_mixed_document_families(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            family_id=uuid4(),
        ),
    ]

    with pytest.raises(VersionResolutionError):
        resolve_document_versions(versions)


def test_missing_intermediate_version(policies):
    with pytest.raises(VersionResolutionError):
        resolve_document_versions(
            [policies[0], policies[2]]
        )


def test_duplicate_version_numbers(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            version_number=1,
        ),
    ]

    with pytest.raises(VersionResolutionError):
        resolve_document_versions(versions)


def test_invalid_effective_date_order(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            effective_from=date(2023, 1, 1),
        ),
    ]

    with pytest.raises(VersionResolutionError):
        resolve_document_versions(versions)


def test_invalid_first_version(policies):
    versions = [
        replace(
            policies[0],
            update_type=DocumentUpdateType.AMENDMENT,
        )
    ]

    with pytest.raises(VersionResolutionError):
        resolve_document_versions(versions)


def test_unsupported_mode(policies):
    with pytest.raises(VersionResolutionError):
        resolve_document_versions(
            policies,
            mode="UNKNOWN",
        )


def test_duplicate_document_identity(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            document_id=policies[0].document_id,
        ),
    ]

    with pytest.raises(VersionResolutionError):
        resolve_document_versions(versions)


def test_updated_leave_entitlement(policies):
    """Verify that the applicable policy produces 24 leaves."""

    entitlements = {
        1: 20,
        2: 22,
        3: 24,
        4: 26,
    }

    result = resolve_document_versions(
        policies,
        today=date(2026, 12, 21),
    )

    selected_version = result[0].version_number

    assert entitlements[selected_version] == 24