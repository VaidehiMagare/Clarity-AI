"""Recognize explicit policy timeline questions without changing the PDF picker."""
import re

from app.services.versioned_retrieval import VersionedRetrieval


def asks_for_history(query: str) -> bool:
    text = " ".join(query.casefold().split())
    subject = re.search(r"\b(?:polic(?:y|ies)|leave|entitlements?|versions?|revisions?)\b", text)
    if not subject:
        return False
    history = re.search(
        r"\b(?:evolved?|evolution|history|historical changes|timeline|"
        r"over (?:the )?(?:years|time)|throughout the years|"
        r"across (?:the )?(?:years|versions)|changed since|"
        r"how (?:has|have|did) .{0,100}?(?:change|changed))\b", text
    )
    return bool(history or (
        re.search(r"\b(?:compare|comparison|changes?|difference|between|versus|vs)\b", text)
        and (len(set(re.findall(r"\b(?:19|20)\d{2}\b", text))) >= 2
             or re.search(r"\bversions\b", text))
    ))


def matching_history(result: VersionedRetrieval) -> VersionedRetrieval:
    """Compare only the family of the highest-ranked match, never unrelated files."""
    by_id = {d.document_id: d for d in result.documents}
    best = max(result.chunks, key=lambda row: row.similarity, default=None)
    first = by_id.get(best.document_id) if best else None
    if not first:
        return VersionedRetrieval(chunks=(), documents=())
    if not first.version:
        return VersionedRetrieval(
            chunks=tuple(c for c in result.chunks if c.document_id == first.document_id),
            documents=(first,),
        )
    family = first.version.family_id
    docs = tuple(d for d in result.documents if d.version and d.version.family_id == family)
    ids = {d.document_id for d in docs}
    return VersionedRetrieval(
        chunks=tuple(c for c in result.chunks if c.document_id in ids),
        documents=docs,
    )
