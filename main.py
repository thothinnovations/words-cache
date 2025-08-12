import asyncio
import logging
import random
import re
import time
from typing import List, Optional

from cache.client import AntonymsContextDb
from cache.configuration import create_antonyms_context_index

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

INDEX_NAME = "idx:antonyms_context"  # <-- garanta que é o mesmo índice criado em create_antonyms_context_index()


async def start_db():
    """Inicializa o client e garante o índice de busca."""
    logging.info("Starting server setup...")
    db = AntonymsContextDb()
    await create_antonyms_context_index(db, reset=False)
    logging.info("Server setup complete.")
    return db


async def listar_palavras_disponiveis(db: AntonymsContextDb) -> List[str]:
    """
    Retorna todas as main_word já armazenadas no Redis (distinct).
    Usa RediSearch FT.AGGREGATE para agrupar por @main_word.
    """
    # Alguns wrappers expõem .redis, outros .client — ajuste se necessário.
    redis = db.redis  # aioredis client

    try:
        # FT.AGGREGATE idx * GROUPBY 1 @main_word REDUCE COUNT 0 AS count
        resp = await redis.execute_command(
            "FT.AGGREGATE",
            INDEX_NAME,
            "*",
            "GROUPBY", "1", "@main_word",
            "REDUCE", "COUNT", "0", "AS", "count",
        )
        # resp vem no formato: [num, [ ['main_word','x'], ['count','N'] ], ... ]
        # Vamos parsear de forma segura.
        palavras = []
        if isinstance(resp, (list, tuple)) and len(resp) >= 1:
            for row in resp[1:]:
                # Cada row é uma lista como [b"main_word", b"feliz", b"count", b"3"]
                d = {row[i].decode() if isinstance(row[i], (bytes, bytearray)) else row[i]:
                     row[i+1].decode() if isinstance(row[i+1], (bytes, bytearray)) else row[i+1]
                     for i in range(0, len(row), 2)}
                mw = d.get("main_word")
                if mw:
                    palavras.append(mw)
        return palavras
    except Exception as e:
        logging.error(f"Falha ao listar palavras via FT.AGGREGATE: {e}")
        return []

def sanitize_context_python(tip_raw: str | None, related_words: list[str] | None) -> str:
    t = (tip_raw or "").strip()
    if not t:
        return "—"
    # corta no primeiro ':'
    if ':' in t:
        t = t.split(':', 1)[0].strip()
    # remove palavras das respostas
    for w in (related_words or []):
        if not w:
            continue
        t = re.sub(rf"\b{re.escape(w)}\b", " ", t, flags=re.IGNORECASE)
        t = re.sub(r"\s{2,}", " ", t).strip()
    return t or "—"


async def obter_palavra_com_contexto(db: AntonymsContextDb, palavras_disponiveis: List[str], palavras_usadas: set) -> Optional[str]:
    """
    Escolhe aleatoriamente uma palavra da lista disponível que ainda não foi usada
    e que tenha contextos no Redis.
    """
    candidatas = [p for p in palavras_disponiveis if p not in palavras_usadas]
    random.shuffle(candidatas)

    for palavra in candidatas:
        contexts_from_cache = await db.list_antonyms_contexts(main_word=palavra)
        if contexts_from_cache:
            ids = [(c.get("antonyms_context_id") or c.get("id")) for c in contexts_from_cache if c]
            logging.info("Palavra '%s' encontrada no cache com %d contexto(s). IDs: %s",
                         palavra, len(contexts_from_cache), ids)

        return palavra

    return None


async def main():
    """Gera as 12 palavras da partida buscando apenas do Redis."""
    db = await start_db()

    palavras_disponiveis = await listar_palavras_disponiveis(db)
    if not palavras_disponiveis:
        logging.error("Nenhuma palavra encontrada no Redis/RediSearch. Verifique o índice e os dados.")
        await db.redis.close()
        return

    partida = []
    palavras_usadas = set()
    num_rodadas = 4

    logging.info(f"\nGerando partida com {num_rodadas} rodadas (somente Redis)...")
    for rodada in range(num_rodadas):
        palavra_principal = await obter_palavra_com_contexto(db, palavras_disponiveis, palavras_usadas)
        if palavra_principal:
            partida.append(palavra_principal)
            palavras_usadas.add(palavra_principal)
            logging.info(f"Rodada {rodada + 1}: Palavra principal '{palavra_principal}'.")
        else:
            logging.error(f"Não foi possível selecionar palavra para a rodada {rodada + 1}.")
            break

    logging.info("\n--- Partida Gerada ---")
    for i, palavra in enumerate(partida):
        logging.info(f"Rodada {i + 1}: {palavra}")

    await db.redis.close()
    logging.info("Script finalizado. Conexão com o Redis fechada.")


if __name__ == "__main__":
    asyncio.run(main())
