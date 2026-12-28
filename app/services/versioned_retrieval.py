"""Version-aware semantic retrieval for ClarityAI."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.models import (
    Document,
    DocumentStatus,
    DocumentVersion,
)
from app.providers.embeddings import EmbeddingProvider
from app.services.fields import field_label
from app.services.retrieval import (
    MAX_RETRIEVAL_LIMIT,
    RetrievedChunk,
    retrieve_chunks,
)
from app.services.version_resolution import (
    VersionCandidate,
    VersionMode,
    VersionResolutionError,
    resolve_document_versions,
)


@dataclass(frozen=True, slots=True)
class EligibleDocument:
    """A document eligible for the requested retrieval mode."""

    document_id: UUID
    version: VersionCandidate | None
    incomplete_or_outdated: bool = False


@dataclass(frozen=True, slots=True)
class VersionedRetrieval:
    """Retrieved chunks and their applicable version metadata."""

    chunks: tuple[RetrievedChunk, ...]
    documents: tuple[EligibleDocument, ...]

    @property
    def document_ids(self) -> tuple[UUID, ...]:
        return tuple(
            document.document_id
            for document in self.documents
        )


def choose_eligible_documents(
    standalone_ids: Sequence[UUID],
    versions: Sequence[VersionCandidate],
    processed_ids: set[UUID],
    document_ids: Sequence[UUID] | None = None,
    mode: VersionMode = VersionMode.CURRENT,
    as_of: date | None = None,
    comparison_start: date | None = None,
    comparison_end: date | None = None,
    today: date | None = None,
    read_selected: bool = False,
) -> list[EligibleDocument]:
    """Resolve applicable versions while respecting PDF selection."""

    if read_selected and (not document_ids or mode != VersionMode.CURRENT):
        raise ValueError("Explicit PDF selection is required without date filters.")

    if document_ids is not None and not document_ids:
        raise ValueError(
            "Select at least one document."
        )

    selected_ids = (
        set(document_ids)
        if document_ids is not None
        else None
    )

    # Validate mode and dates even when no version families exist.
    resolve_document_versions(
        [],
        mode=mode,
        as_of=as_of,
        comparison_start=comparison_start,
        comparison_end=comparison_end,
        today=today,
    )

    eligible = []

    # Standalone PDFs remain searchable in every mode.
    for document_id in standalone_ids:

        if document_id not in processed_ids:
            continue

        if (
            selected_ids is not None
            and document_id not in selected_ids
        ):
            continue

        eligible.append(
            EligibleDocument(
                document_id=document_id,
                version=None,
            )
        )

    # Group all version records by document family.
    families: dict[UUID, list[VersionCandidate]] = defaultdict(
        list
    )

    for version in versions:
        families[version.family_id].append(version)

    for family_versions in families.values():

        # Ignore unrelated document families.
        if selected_ids is not None:

            if not any(
                version.document_id in selected_ids
                for version in family_versions
            ):
                continue

        # Resolve the complete history before applying selection.
        applicable = resolve_document_versions(
            family_versions,
            mode=mode,
            as_of=as_of,
            comparison_start=comparison_start,
            comparison_end=comparison_end,
            today=today,
        )

        if read_selected:
            # Other versions inform the warning only. Never retrieve their text.
            chosen = [
                v for v in family_versions
                if v.document_id in selected_ids and v.document_id in processed_ids
            ]
            active_ids = {v.document_id for v in applicable}
            partial = not active_ids.issubset({v.document_id for v in chosen})
            eligible.extend(
                EligibleDocument(
                    document_id=v.document_id,
                    version=v,
                    incomplete_or_outdated=partial or v.document_id not in active_ids,
                )
                for v in chosen
            )
            continue

        if mode != VersionMode.COMPARE:

            # Avoid answering from an incomplete active policy.
            if any(
                version.document_id not in processed_ids
                for version in applicable
            ):
                continue

            # Respect explicit selections without silently adding
            # documents that the user did not select.
            if selected_ids is not None and any(
                version.document_id not in selected_ids
                for version in applicable
            ):
                continue

        for version in applicable:

            if version.document_id not in processed_ids:
                continue

            if (
                selected_ids is not None
                and version.document_id not in selected_ids
            ):
                continue

            eligible.append(
                EligibleDocument(
                    document_id=version.document_id,
                    version=version,
                )
            )

    return eligible


async def get_eligible_documents(
    db: AsyncSession,
    user_id: UUID,
    document_ids: Sequence[UUID] | None = None,
    mode: VersionMode = VersionMode.CURRENT,
    as_of: date | None = None,
    comparison_start: date | None = None,
    comparison_end: date | None = None,
    today: date | None = None,
    read_selected: bool = False,
) -> list[EligibleDocument]:
    """Load owned documents and resolve applicable versions."""

    await set_current_user_id(db, user_id)

    # Load the complete owned history, including standalone PDFs.
    statement = (
        select(Document, DocumentVersion)
        .outerjoin(
            DocumentVersion,
            and_(
                Document.id == DocumentVersion.document_id,
                Document.user_id == DocumentVersion.user_id,
            ),
        )
        .where(Document.user_id == user_id)
        .order_by(Document.id.asc())
    )

    result = await db.execute(statement)

    standalone_ids = []
    versions = []
    processed_ids = set()

    for document, version in result.all():

        if document.status == DocumentStatus.PROCESSED:
            processed_ids.add(document.id)

        if version is None:
            standalone_ids.append(document.id)

        else:
            versions.append(
                VersionCandidate(
                    document_id=version.document_id,
                    family_id=version.family_id,
                    version_number=version.version_number,
                    update_type=version.update_type,
                    effective_from=version.effective_from,
                    effective_to=version.effective_to,
                )
            )

    return choose_eligible_documents(
        standalone_ids=standalone_ids,
        versions=versions,
        processed_ids=processed_ids,
        document_ids=document_ids,
        mode=mode,
        as_of=as_of,
        comparison_start=comparison_start,
        comparison_end=comparison_end,
        today=today,
        read_selected=read_selected,
    )


async def retrieve_versioned_chunks(
    db: AsyncSession,
    user_id: UUID,
    query: str,
    document_ids: Sequence[UUID] | None = None,
    mode: VersionMode = VersionMode.CURRENT,
    as_of: date | None = None,
    comparison_start: date | None = None,
    comparison_end: date | None = None,
    limit: int = 10,
    provider: EmbeddingProvider | None = None,
    today: date | None = None,
    read_selected: bool = False,
) -> VersionedRetrieval:
    """Perform semantic search against applicable documents."""

    if not isinstance(query, str) or not query.strip():
        raise ValueError(
            "Search query cannot be empty."
        )

    if type(limit) is not int or not 1 <= limit <= MAX_RETRIEVAL_LIMIT:
        raise ValueError(
            "Invalid retrieval limit."
        )

    eligible = await get_eligible_documents(
        db=db,
        user_id=user_id,
        document_ids=document_ids,
        mode=mode,
        as_of=as_of,
        comparison_start=comparison_start,
        comparison_end=comparison_end,
        today=today,
        **({"read_selected": True} if read_selected else {}),
    )

    # Never widen an empty selection to all documents.
    if not eligible:
        return VersionedRetrieval(
            chunks=(),
            documents=(),
        )

    eligible_ids = [
        document.document_id
        for document in eligible
    ]

    label = field_label(query) if read_selected and len(eligible_ids) == 1 else None
    chunks = await retrieve_chunks(
        db=db,
        user_id=user_id,
        query=query,
        document_ids=eligible_ids,
        limit=limit,
        provider=provider,
        **({"exact_label": label} if label else {}),
    )

    return VersionedRetrieval(
        chunks=tuple(chunks),
        documents=tuple(eligible),
    )