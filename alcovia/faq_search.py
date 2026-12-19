"""FAQ visibility filtering and lightweight relevance search."""

from __future__ import annotations

import re

STOPWORDS = {
    "a",
    "about",
    "am",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "could",
    "did",
    "do",
    "does",
    "for",
    "from",
    "get",
    "got",
    "has",
    "have",
    "how",
    "i",
    "if",
    "in",
    "is",
    "it",
    "me",
    "my",
    "no",
    "not",
    "of",
    "on",
    "or",
    "our",
    "should",
    "that",
    "the",
    "their",
    "there",
    "this",
    "to",
    "was",
    "we",
    "were",
    "what",
    "when",
    "where",
    "who",
    "will",
    "with",
    "would",
    "yes",
    "you",
    "your",
}


def _stem(word: str) -> str:
    """Small suffix stripper so 'missed' matches 'misses', 'workshops' -> 'workshop'."""
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > 5 and word.endswith("ing"):
        word = word[:-3]
    elif len(word) > 4 and word.endswith("ed"):
        word = word[:-2]
    elif len(word) > 4 and word.endswith("es"):
        word = word[:-2]
    elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
    return word


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", str(text).lower())
    return [_stem(word) for word in words if word not in STOPWORDS and len(word) > 1]


def _normalised_phrase(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower()))


def faq_visible_to_role(faq: dict, role: str) -> bool:
    audience = faq.get("audience", "all")
    if audience == "all":
        return True
    if audience == "internal":
        return role == "coach"
    if isinstance(audience, list):
        return role in audience or "all" in audience
    return audience == role


def search_faqs(faqs: list[dict], query: str, role: str) -> list[dict]:
    query_tokens = set(_tokens(query))
    phrase = _normalised_phrase(query)
    scored: list[tuple[int, int, str, dict]] = []

    for faq in faqs:
        if not faq_visible_to_role(faq, role):
            continue
        question_tokens = set(_tokens(faq.get("question", "")))
        answer_tokens = set(_tokens(faq.get("answer", "")))
        category_tokens = set(_tokens(faq.get("category", "")))

        score = 0
        for token in query_tokens:
            if token in question_tokens:
                score += 4
            if token in answer_tokens:
                score += 1
            if token in category_tokens:
                score += 2
        if phrase and phrase in _normalised_phrase(faq.get("question", "")):
            score += 8
        elif phrase and phrase in _normalised_phrase(faq.get("answer", "")):
            score += 3

        # Require a reasonably strong match (question hit or several answer
        # hits) so an unrelated shared word like "discount" is not presented
        # as an answer.
        if score >= 5:
            updated_key = int(faq["updated_at"].replace("-", ""))
            scored.append((score, updated_key, faq["faq_id"], faq))

    # Highest relevance first; newer answers break ties. Keep the list small
    # enough for the model to read while preserving genuinely relevant hits.
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [
        {
            "faq_id": faq["faq_id"],
            "question": faq["question"],
            "answer": faq["answer"],
            "updated_at": faq["updated_at"],
        }
        for _, _, _, faq in scored[:5]
    ]
