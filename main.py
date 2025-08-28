import logging
import random
import re
from typing import List, Optional
from starlette.config import Config

from cache.client import GameContextDb
from cache.configuration import create_game_context_index

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

config = Config(".env")
GAME_MODE = config("GAME_MODE", default="antonyms")


async def start_db() -> GameContextDb:
    logging.info(f"Starting server setup for GAME_MODE='{GAME_MODE}'...")
    db = GameContextDb(game_mode=GAME_MODE)
    await create_game_context_index(db, reset=False)
    logging.info("Server setup complete.")
    return db


async def listar_palavras_disponiveis(db: GameContextDb) -> List[str]:
    """Lista todas as main_word distintas usando FT.AGGREGATE."""
    redis = db.redis
    try:
        resp = await redis.execute_command(
            "FT.AGGREGATE",
            db.index_name,
            "*",
            "GROUPBY", "1", "@main_word",
            "REDUCE", "COUNT", "0", "AS", "count",
        )
        palavras: List[str] = []
        if isinstance(resp, (list, tuple)) and len(resp) >= 1:
            for row in resp[1:]:
                d = {}
                for i in range(0, len(row), 2):
                    k = row[i];
                    v = row[i + 1] if i + 1 < len(row) else None
                    if isinstance(k, (bytes, bytearray)): k = k.decode()
                    if isinstance(v, (bytes, bytearray)): v = v.decode()
                    d[k] = v
                mw = d.get("main_word")
                if mw: palavras.append(mw)
        return palavras
    except Exception as e:
        logging.error(f"Falha ao listar palavras via FT.AGGREGATE: {e}")
        return []


def sanitize_context_python(tip_raw: Optional[str], related_words: Optional[list[str]]) -> str:
    t = (tip_raw or "").strip()
    if not t: return "—"
    if ':' in t: t = t.split(':', 1)[0].strip()
    for w in (related_words or []):
        if not w: continue
        t = re.sub(rf"\\b{re.escape(w)}\\b", " ", t, flags=re.IGNORECASE)
        t = re.sub(r"\\s{2,}", " ", t).strip()
    return t or "—"


async def obter_palavra_com_contexto(db: GameContextDb, main_word: str) -> Optional[dict]:
    """Um contexto aleatório para a main_word."""
    try:
        contextos = await db.list_contexts(main_word=main_word, limit=100)
        if not contextos: return None
        ctx = random.choice(contextos)
        ctx['context_tip'] = sanitize_context_python(ctx.get('context_tip'), ctx.get('related_words'))
        return ctx
    except Exception as e:
        logging.error(f"Erro em obter_palavra_com_contexto({main_word}): {e}")
        return None
