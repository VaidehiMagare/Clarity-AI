"""Retrieval-augmented answer generation for ClarityAI."""

# Implement the RAG orchestration service

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationError,
    field_validator,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import RAGSettings
from app.providers.embeddings import EmbeddingProvider
from app.providers.llm import LLMProvider
from app.services.context_selection import (
    SelectedContext,
    select_context,
)
from app.services.document_overview import load_overview, overview_intent
from app.services.llm import generate_answer
from app.services.policy_history import asks_for_history, matching_history
from app.services.prompt_builder import build_grounded_prompt
from app.services.version_resolution import (
    VersionCandidate,
    VersionMode,
)
from app.services.versioned_retrieval import (
    retrieve_versioned_chunks,
)


FALLBACK_ANSWER = (
    "I couldn't find sufficient information in your "
    "uploaded documents to answer this question."
)


# Keep length limits and citation validation in the local Pydantic models.
ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["claims"],
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "source_ids"],
                "properties": {
                    "text": {"type": "string"},
                    "source_ids": {"type": "array", "items": {"type": "integer"}},
                },
            },
        },
    },
}


class GeneratedClaim(BaseModel):
    """One factual statement produced by the language model."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(
        min_length=1,
        max_length=4000,
    )

    source_ids: list[StrictInt] = Field(
        min_length=1,
        max_length=20,
    )

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError(
                "Claim text cannot be blank."
            )

        return value


class GeneratedResponse(BaseModel):
    """Expected structured output from the language model."""

    model_config = ConfigDict(extra="forbid")

    claims: list[GeneratedClaim] = Field(
        max_length=30,
    )


@dataclass(frozen=True, slots=True)
class Citation:
    """Verified source metadata for the frontend."""

    source_id: int
    document_id: UUID
    chunk_id: UUID
    filename: str
    page_number: int
    chunk_index: int
    excerpt: str
    version_number: int | None
    effective_from: date | None


@dataclass(frozen=True, slots=True)
class RAGAnswer:
    """Final document-grounded answer."""

    answer: str
    citations: tuple[Citation, ...]
    has_answer: bool


def fallback_answer() -> RAGAnswer:
    """Return a consistent insufficient-information response."""

    return RAGAnswer(
        answer=FALLBACK_ANSWER,
        citations=(),
        has_answer=False,
    )


def validate_generated_answer(
    raw_answer: str,
    context: SelectedContext,
    versions: dict[UUID, VersionCandidate] | None = None,
    *,
    warning_ids: frozenset[UUID] = frozenset(),
) -> RAGAnswer:
    """Validate generated claims and reconstruct their citations."""

    version_map = versions or {}

    try:
        generated = GeneratedResponse.model_validate_json(
            raw_answer
        )

    except ValidationError:
        return fallback_answer()

    if not generated.claims:
        return fallback_answer()

    used_sources = set()
    answer_parts = []

    for claim in generated.claims:

        source_ids = list(
            dict.fromkeys(claim.source_ids)
        )

        # Reject references outside the supplied context.
        if any(
            source_id < 1
            or source_id > context.passage_count
            for source_id in source_ids
        ):
            return fallback_answer()

        # Citation markers must be constructed by the backend.
        if "[" in claim.text or "]" in claim.text:
            return fallback_answer()

        used_sources.update(source_ids)

        markers = " ".join(
            f"[{source_id}]"
            for source_id in source_ids
        )

        answer_parts.append(
            f"{claim.text} {markers}"
        )

    citations = []

    for source_id in sorted(used_sources):

        passage = context.passages[source_id - 1]

        if not passage.sources:
            return fallback_answer()

        for source in passage.sources:

            version = version_map.get(
                source.document_id
            )

            citations.append(
                Citation(
                    source_id=source_id,
                    document_id=source.document_id,
                    chunk_id=source.chunk_id,
                    filename=source.filename,
                    page_number=source.page_number,
                    chunk_index=source.chunk_index,
                    excerpt=passage.content,
                    version_number=(
                        version.version_number
                        if version is not None
                        else None
                    ),
                    effective_from=(
                        version.effective_from
                        if version is not None
                        else None
                    ),
                )
            )

    # A stale PDF unrelated to the cited answer should not trigger a warning.
    if any(c.document_id in warning_ids for c in citations):
        answer_parts.insert(
            0,
            "A cited PDF is outside the current policy or the selection omits "
            "an active provision. This answer describes the selected files only.",
        )

    return RAGAnswer(
        answer="\n\n".join(answer_parts),
        citations=tuple(citations),
        has_answer=True,
    )


async def generate_rag_answer(
    db: AsyncSession,
    user_id: UUID,
    query: str,
    document_ids: Sequence[UUID] | None = None,
    mode: VersionMode = VersionMode.CURRENT,
    as_of: date | None = None,
    comparison_start: date | None = None,
    comparison_end: date | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    llm_provider: LLMProvider | None = None,
    settings: RAGSettings | None = None,
    read_selected: bool = False,
) -> RAGAnswer:
    """Retrieve relevant evidence and generate a grounded answer."""

    if not isinstance(query, str) or not query.strip():
        raise ValueError(
            "Question cannot be empty."
        )

    query = query.strip()

    if len(query) > 1000:
        raise ValueError(
            "Question exceeds the maximum length."
        )

    mode = VersionMode(mode)

    config = settings or RAGSettings()

    auto_history = (
        mode == VersionMode.CURRENT and document_ids is None and not read_selected
        and as_of is None and comparison_start is None and comparison_end is None
        and asks_for_history(query)
    )
    if auto_history:
        mode = VersionMode.COMPARE
        comparison_end = date.today()

    # Step 1: Retrieve eligible document passages.
    intent = None
    extra = ""
    sampled = False
    if mode == VersionMode.CURRENT and all(d is None for d in (as_of, comparison_start, comparison_end)):
        intent = overview_intent(query)
    if intent:
        retrieval, sampled = await load_overview(
            db, user_id, document_ids, read_selected, intent,
            min(config.rag_max_context_chunks, config.rag_retrieval_limit),
        )
        if len(retrieval.documents) > 1 or len(set(document_ids or ())) > 1:
            return RAGAnswer("Please select one PDF and ask again.", (), False)
        if intent == "title":
            extra = ("Return only the explicit printed title or heading in the opening "
                     "passages, verbatim. Never infer a title from a filename. "
                     "If no title is visible, return an empty claims array.")
        else:
            extra = ("Summarize the document type, purpose and key facts supported by "
                     "the excerpts. Cite each claim. Do not assume missing details.")
    else:
        retrieval = await retrieve_versioned_chunks(
            db=db,
            user_id=user_id,
            query=query,
            document_ids=document_ids,
            mode=mode,
            as_of=as_of,
            comparison_start=comparison_start,
            comparison_end=comparison_end,
            limit=config.rag_retrieval_limit,
            provider=embedding_provider,
            **({"read_selected": True} if read_selected else {}),
        )

    if auto_history and any(d.version for d in retrieval.documents):
        retrieval = matching_history(retrieval)
    if auto_history and not any(d.version for d in retrieval.documents):
        # A standalone document can describe a timeline in its own text.
        mode = VersionMode.CURRENT
        comparison_end = None

    if not retrieval.chunks:
        return fallback_answer()

    # Step 2: Apply relevance filtering and deduplication.
    context = select_context(
        retrieval.chunks,
        settings=config,
        **({"ordered_evidence": True} if intent else {}),
        **({"field_query": query} if read_selected and len(document_ids or ()) == 1 else {}),
    )

    if not context.has_context:
        return fallback_answer()

    # Step 3: Preserve version information.
    versions = {
        document.document_id: document.version
        for document in retrieval.documents
        if document.version is not None
    }

    represented_ids = {
        source.document_id
        for passage in context.passages
        for source in passage.sources
    }

    # Comparison requests must have evidence from the expected PDFs.
    if mode == VersionMode.COMPARE:

        expected_ids = set(retrieval.document_ids)

        if (
            len(expected_ids) < 2
            or not expected_ids.issubset(represented_ids)
        ):
            return fallback_answer()

    # Require complete applicable version-family coverage.
    # This prevents an amendment from being silently omitted.
    if mode != VersionMode.COMPARE:

        represented_families = {
            version.family_id
            for document_id, version in versions.items()
            if document_id in represented_ids
        }

        for document_id, version in versions.items():

            if (
                version.family_id in represented_families
                and document_id not in represented_ids
            ):
                return fallback_answer()

    # Step 4: Build structured instructions and evidence.
    prompt = build_grounded_prompt(
        query=query,
        context=context,
        versions=versions,
        mode=mode,
        as_of=as_of,
        comparison_start=comparison_start,
        comparison_end=comparison_end,
        **({"read_selected": True} if read_selected else {}),
    )

    # Step 5: Generate an answer using the language model.
    raw_answer = await generate_answer(
        system_prompt=(
            prompt.system_prompt
            + "\n" + extra
            + "\nOnly attribute a development location when directly supported. "
            "An exam venue, host or course provider alone is insufficient."
            + ("\nDescribe the requested timeline chronologically. Cite each version "
               "and preserve its effective date and exact values. Do not invent changes."
               if auto_history else "")
            + "\nGroup long lists by category. Use at most 30 concise claims. "
            "Each claim needs nonempty text and at least one integer source ID. "
            "Use an empty claims array for unsupported answers."
        ),
        user_prompt=prompt.user_prompt,
        provider=llm_provider,
        response_schema=ANSWER_SCHEMA,
    )

    warning_ids = frozenset(
        doc.document_id for doc in retrieval.documents
        if read_selected and doc.incomplete_or_outdated
    )

    # Step 6: Validate the returned citation references.
    result = validate_generated_answer(
        warning_ids=warning_ids,
        raw_answer=raw_answer,
        context=context,
        versions=versions,
    )
    if intent == "summary" and sampled and result.has_answer:
        return RAGAnswer("Overview based on sampled excerpts.\n\n" + result.answer,
                         result.citations, True)
    if intent == "title" and not result.has_answer:
        return RAGAnswer(
            "I couldn't verify a printed title in the opening text. Uploaded filename: "
            + retrieval.chunks[0].filename, (), False,
        )
    return result
