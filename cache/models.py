from dataclasses import dataclass
from typing import Optional, List

from .helpers import tz_now


def new_antonyms_context(
    antonyms_context_id: int,
    context_number: int,
    main_word: str,
    related_words: List[str],
    context_tip: Optional[str] = None
) -> dict:
    """
    Returns a new antonyms_context document.
    """
    now = tz_now()
    return {
        "antonyms_context_id": antonyms_context_id,
        "context_tip": context_tip,
        "context_number": context_number,
        "main_word": main_word,
        "related_words": related_words,
        "date_created": now.isoformat(),
        "udate_created": now.timestamp(),
    }


@dataclass
class AntonymsContextState:
    """Field names used inside the antonyms_context JSON document."""
    context_tip = "context_tip"
    context_number = "context_number"
    main_word = "main_word"
    related_words = "related_words"
    date_created = "date_created"
    udate_created = "udate_created"