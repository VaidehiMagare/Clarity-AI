"""Limited exact-label retrieval for short, factual questions."""
import re


def field_label(query):
    tokens = set(re.findall(r"[a-z]+", query.casefold()))
    labels = tokens & {"gpa", "cgpa", "isbn", "sku", "gstin", "ifsc", "doi"}
    if len(labels) != 1 or len(tokens) > 12:
        return None
    return next(iter(labels))


def contains_label(content, label):
    return bool(label and re.search(r"\b" + re.escape(label) + r"\b", content, re.I))


def direct_field(query):
    return bool(field_label(query) and re.fullmatch(
        r"(?:what(?: is|'s) |show |give me )?(?:(?:the|his|her|their) )?"
        r"[a-z]+(?: in this document)?[ ?.]*", query.strip(), re.I
    ))
