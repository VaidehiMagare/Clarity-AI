"""Bounded, ordered evidence for single-document overview questions."""
import re

from sqlalchemy import select

from app.models import Document, DocumentChunk, DocumentStatus
from app.services.retrieval import RetrievedChunk
from app.services.versioned_retrieval import VersionedRetrieval, get_eligible_documents


FILE = r"(?:(?:the|my|this|that|a) )?(?:(?:uploaded|selected) )?(?:pdf|doc|document|file|certificate)"


def overview_intent(question):
    text = " ".join(question.casefold().replace("what's", "what is").split()).strip(" .!?")
    text = re.sub(r"^(?:so |please |can you |could you |tell me |give me |show me )+", "", text)
    if re.fullmatch(rf"(?:(?:what is )?(?:the )?title of {FILE}|what is {FILE} called|"
                    rf"(?:what is )?(?:the )?{FILE} title)", text):
        return "title"
    if re.fullmatch(rf"(?:summari[sz]e {FILE}|what is {FILE} about|"
                    rf"(?:(?:a|the) )?(?:(?:brief|short|quick) )?summary of "
                    rf"(?:{FILE}|what {FILE} is about))", text):
        return "summary"
    return None


def sample_indices(indices, limit):
    if len(indices) <= limit:
        return indices
    if limit == 1:
        return indices[:1]
    return [indices[i * (len(indices) - 1) // (limit - 1)] for i in range(limit)]


async def load_overview(db, user_id, document_ids, read_selected, intent, limit):
    """Resolve ownership and version eligibility before reading any passage."""
    if (read_selected or document_ids is not None) and not document_ids:
        return VersionedRetrieval((), ()), False
    docs = await get_eligible_documents(
        db=db, user_id=user_id, document_ids=document_ids, read_selected=read_selected
    )
    if len(docs) != 1 or (document_ids and len(set(document_ids)) != 1):
        return VersionedRetrieval((), tuple(docs)), False

    chunk = DocumentChunk
    filters = (chunk.user_id == user_id, chunk.document_id == docs[0].document_id)
    indices = (await db.scalars(
        select(chunk.chunk_index).where(*filters).order_by(chunk.chunk_index)
    )).all()
    chosen = indices[:min(limit, 2)] if intent == "title" else sample_indices(indices, limit)
    statement = (
        select(chunk.id, chunk.document_id, Document.original_filename,
               chunk.page_number, chunk.chunk_index, chunk.content)
        .select_from(chunk).join(Document, Document.id == chunk.document_id)
        .where(*filters, Document.user_id == user_id,
               Document.status == DocumentStatus.PROCESSED, chunk.chunk_index.in_(chosen))
        .order_by(chunk.chunk_index)
    )
    rows = (await db.execute(statement)).all()
    # Positional evidence has no cosine ranking. Equal scores retain document order.
    chunks = tuple(RetrievedChunk(*row, similarity=0.0) for row in rows)
    return VersionedRetrieval(chunks, tuple(docs)), len(indices) > len(chosen)
