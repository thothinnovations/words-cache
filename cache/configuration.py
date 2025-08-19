# cache/configuration.py

from typing import Tuple, TYPE_CHECKING
from redis.commands.search.field import TagField, NumericField

from .helpers import create_redis_search_index

# Bloco adicionado para resolver a referência de tipo para a IDE
if TYPE_CHECKING:
    from .client import AntonymsContextDb


async def set_notify_KEA(db: 'AntonymsContextDb') -> None:
    """Set redis to notify: [K]ey-space, [E]vent, [A]ll-datatypes"""
    await db.redis.config_set("notify-keyspace-events", "KEA")


async def create_antonyms_context_index(
    db: 'AntonymsContextDb',
    raise_err: bool = False,
    reset: bool = False
) -> None:
    """
    Creates the RediSearch index for antonyms_context documents.
    """
    schema: Tuple = (
        TagField("$.main_word", as_name="main_word"),
        NumericField("$.context_number", as_name="context_number"),
        NumericField("$.udate_created", as_name="udate_created"),
    )
    await create_redis_search_index(
        db,
        schema,
        name="antonyms_context",
        raise_err=raise_err,
        reset=reset
    )