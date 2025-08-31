from datetime import datetime
from typing import Optional, List

import pytz


def new_game_context(
        context_id: int,
        context_number: int,
        main_word: str,
        related_words: List[str],
        context_tip: Optional[str] = None
) -> dict:
    now = datetime.now(pytz.utc)
    return {
        "id": context_id,
        "context_tip": context_tip,
        "context_number": context_number,
        "main_word": main_word,
        "related_words": related_words,
        "date_created": now.isoformat(),
        "udate_created": now.timestamp(),
    }
