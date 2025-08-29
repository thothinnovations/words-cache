import asyncio
import logging
from typing import List

from cache.client import GameContextDb
from cache.configuration import create_antonyms_context_index, set_notify_KEA
from scraper.functions import scrape_antonyms_find


async def start_db() -> GameContextDb:
    logging.info(f"Starting server setup for GAME_MODE='{GAME_MODE}'...")
    db = GameContextDb(game_mode=GAME_MODE)
    await create_game_context_index(db, reset=False)
    logging.info("Server setup complete.")
    return db

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


async def start_db():
    """Initializes the database client and sets up the search index."""
    logging.info("Starting server setup...")
    db = GameContextDb()
    await set_notify_KEA(db)
    await create_antonyms_context_index(db, reset=False)
    logging.info("Server setup complete.")
    return db


def load_wordlist(caminho: str = 'lexico.txt') -> List[str]:
    """Carrega as palavras do arquivo 'lexico.txt' em uma lista."""
    try:
        with open(caminho, 'r', encoding='utf-8') as f:
            return [linha.strip().lower() for linha in f if linha.strip()]
    except FileNotFoundError:
        logging.error(f"Erro: Arquivo '{caminho}' não encontrado.")
        return []


async def main():
    """Função principal para gerar as 12 palavras da partida."""
    wordlist: list[str] = load_wordlist()
    if not wordlist:
        return -1

    db = await start_db()

    i = 0
    while i < len(wordlist):
        curr_word = wordlist[i]

        contexts_from_cache = await db.list_antonyms_contexts(main_word=curr_word)
        if contexts_from_cache:
            logging.info(f"[{i}] {curr_word} already cached.")
            i += 1
            continue

        URL = f"https://www.antonimos.com.br/{curr_word}"
        HEADERS = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }

        try:
            scraped_contexts = scrape_antonyms_find(URL, headers=HEADERS)
        except Exception as _:
            logging.error(f"[{i}] {curr_word} not found!")
            i += 1
            continue

        if not scraped_contexts:
            i += 1
            continue

        logging.info(f"[{i}] Scraping {curr_word} contexts...")
        for ctx in scraped_contexts:
            await db.create_antonyms_context(
                context_number=ctx["context_number"],
                main_word=curr_word,
                related_words=ctx["related_words"],
                context_tip=ctx["context_tip"],
            )
        i += 1

    await db.redis.close()

    logging.info("Script finalizado. Conexão com o Redis fechada.")
    return 0


if __name__ == "__main__":
    asyncio.run(main())