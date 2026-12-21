"""Tests for version-aware semantic retrieval."""

from dataclasses import replace
from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.models import DocumentUpdateType
from app.services import versioned_retrieval
from app.services.version_resolution import (
    VersionCandidate,
    VersionMode,
    VersionResolutionError,
)
from app.services.versioned_retrieval import (
    EligibleDocument,
    choose_eligible_documents,
    retrieve_versioned_chunks,
)


@pytest.fixture
def policies():
    """Create a predictable company policy history."""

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


def choose(
    versions,
    standalone=None,
    processed=None,
    **kwargs,
):
    """Resolve documents using a fixed reference date."""

    standalone = standalone or []

    if processed is None:
        processed = {
            version.document_id
            for version in versions
        }

        processed.update(standalone)

    return choose_eligible_documents(
        standalone_ids=standalone,
        versions=versions,
        processed_ids=processed,
        today=date(2026, 12, 21),
        **kwargs,
    )


def ids(result):
    return [
        document.document_id
        for document in result
    ]


def test_current_version_selected(policies):
    result = choose(policies)

    assert ids(result) == [
        policies[2].document_id
    ]


def test_historical_version_selected(policies):
    result = choose(
        policies,
        mode=VersionMode.AS_OF,
        as_of=date(2024, 6, 1),
    )

    assert ids(result) == [
        policies[0].document_id
    ]


def test_future_version_excluded(policies):
    result = choose(policies)

    assert policies[3].document_id not in ids(result)


def test_compare_all_versions(policies):
    result = choose(
        policies,
        mode=VersionMode.COMPARE,
    )

    assert len(result) == 4


def test_compare_selected_years(policies):
    result = choose(
        policies,
        mode=VersionMode.COMPARE,
        comparison_start=date(2025, 1, 1),
        comparison_end=date(2026, 12, 31),
    )

    assert ids(result) == [
        policies[1].document_id,
        policies[2].document_id,
    ]


def test_standalone_document():
    document_id = uuid4()

    result = choose(
        [],
        standalone=[document_id],
    )

    assert ids(result) == [document_id]
    assert result[0].version is None


def test_standalone_and_versioned_documents(policies):
    standalone = uuid4()

    result = choose(
        policies,
        standalone=[standalone],
    )

    assert set(ids(result)) == {
        standalone,
        policies[2].document_id,
    }


def test_unprocessed_standalone_excluded():
    result = choose(
        [],
        standalone=[uuid4()],
        processed=set(),
    )

    assert result == []


def test_outdated_explicit_selection(policies):
    result = choose(
        policies,
        document_ids=[policies[0].document_id],
    )

    assert result == []


def test_current_explicit_selection(policies):
    result = choose(
        policies,
        document_ids=[policies[2].document_id],
    )

    assert ids(result) == [
        policies[2].document_id
    ]


def test_historical_explicit_selection(policies):
    result = choose(
        policies,
        document_ids=[policies[0].document_id],
        mode=VersionMode.AS_OF,
        as_of=date(2024, 6, 1),
    )

    assert ids(result) == [
        policies[0].document_id
    ]


def test_nonexistent_selection(policies):
    result = choose(
        policies,
        document_ids=[uuid4()],
    )

    assert result == []


def test_empty_selection_rejected(policies):
    with pytest.raises(ValueError):
        choose(
            policies,
            document_ids=[],
        )


def test_active_amendment_included(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            update_type=DocumentUpdateType.AMENDMENT,
        ),
    ]

    result = choose(versions)

    assert len(result) == 2


def test_incomplete_amendment_selection_excluded(policies):
    versions = [
        policies[0],
        replace(
            policies[1],
            update_type=DocumentUpdateType.AMENDMENT,
        ),
    ]

    result = choose(
        versions,
        document_ids=[policies[0].document_id],
    )

    assert result == []


def test_unprocessed_current_version_does_not_restore_old(
    policies,
):
    processed = {
        policies[0].document_id,
        policies[1].document_id,
    }

    result = choose(
        policies,
        processed=processed,
    )

    assert result == []


def test_multiple_document_families(policies):
    second_family = VersionCandidate(
        document_id=uuid4(),
        family_id=uuid4(),
        version_number=1,
        update_type=DocumentUpdateType.ORIGINAL,
        effective_from=date(2025, 1, 1),
    )

    result = choose(
        [*policies, second_family]
    )

    assert set(ids(result)) == {
        policies[2].document_id,
        second_family.document_id,
    }


def test_expired_policy_excluded(policies):
    versions = [
        replace(
            policies[0],
            effective_to=date(2025, 12, 31),
        )
    ]

    assert choose(versions) == []


def test_invalid_historical_request():
    with pytest.raises(VersionResolutionError):
        choose(
            [],
            mode=VersionMode.AS_OF,
        )


def test_invalid_comparison_range(policies):
    with pytest.raises(VersionResolutionError):
        choose(
            policies,
            mode=VersionMode.COMPARE,
            comparison_start=date(2026, 1, 1),
            comparison_end=date(2024, 1, 1),
        )


@pytest.mark.anyio
async def test_no_eligible_documents_skips_retrieval(
    monkeypatch,
):
    eligible_mock = AsyncMock(return_value=[])
    retrieval_mock = AsyncMock()

    monkeypatch.setattr(
        versioned_retrieval,
        "get_eligible_documents",
        eligible_mock,
    )

    monkeypatch.setattr(
        versioned_retrieval,
        "retrieve_chunks",
        retrieval_mock,
    )

    result = await retrieve_versioned_chunks(
        db=AsyncMock(),
        user_id=uuid4(),
        query="How many annual leaves are available?",
    )

    assert result.chunks == ()
    assert result.documents == ()

    retrieval_mock.assert_not_awaited()


@pytest.mark.anyio
async def test_only_eligible_ids_passed_to_search(
    monkeypatch,
):
    document_id = uuid4()

    eligible = EligibleDocument(
        document_id=document_id,
        version=None,
    )

    monkeypatch.setattr(
        versioned_retrieval,
        "get_eligible_documents",
        AsyncMock(return_value=[eligible]),
    )

    retrieval_mock = AsyncMock(return_value=[])

    monkeypatch.setattr(
        versioned_retrieval,
        "retrieve_chunks",
        retrieval_mock,
    )

    result = await retrieve_versioned_chunks(
        db=AsyncMock(),
        user_id=uuid4(),
        query="Leave policy",
    )

    retrieval_mock.assert_awaited_once()

    assert (
        retrieval_mock.await_args.kwargs["document_ids"]
        == [document_id]
    )

    assert result.document_ids == (document_id,)


@pytest.mark.anyio
async def test_empty_query_rejected():
    with pytest.raises(ValueError):
        await retrieve_versioned_chunks(
            db=AsyncMock(),
            user_id=uuid4(),
            query="   ",
        )


@pytest.mark.anyio
async def test_invalid_retrieval_limit():
    with pytest.raises(ValueError):
        await retrieve_versioned_chunks(
            db=AsyncMock(),
            user_id=uuid4(),
            query="Leave policy",
            limit=100,
        )