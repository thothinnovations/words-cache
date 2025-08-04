import asyncio
import logging
#E
from cache.client import AntonymsContextDb
from cache.configuration import create_antonyms_context_index, set_notify_KEA
from scraper.functions import  scrape_antonyms_find, save_antonyms_csv

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


async def start_db():
    """Initializes the database client and sets up the search index."""
    logging.info("Starting server setup...")
    db = AntonymsContextDb()
    # await set_notify_KEA(db)
    await create_antonyms_context_index(db, reset=False)
    logging.info("Server setup complete.")
    return db


async def main():
    """Main function to run demonstration."""
    # --- Configuration ---
    # The URL of the page we want to scrape.
    URL = "https://www.antonimos.com.br/vencido/"
    # "https://www.antonimos.com.br/vencido/"

    # It's a best practice to send headers to mimic a real browser visit.
    # Some websites may block requests without a valid User-Agent.
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }

    # db = await start_db()
    data = scrape_antonyms_find(URL, headers=HEADERS)
    save_antonyms_csv(data, "problema_antonyms.csv")

    while True:  # TODO: remove later: infinite idle loop
        continue

    # ###### DEMO

    # # --- Create data to test persistence ---
    # logging.info("Attempting to create a new context for 'egoísta'...")
    # # Check if a context for 'egoísta' already exists to avoid re-creating it on every run
    # existing_contexts = await db.list_antonyms_contexts(main_word="egoísta")
    # if not existing_contexts:
    #     context = await db.create_antonyms_context(
    #         context_number=1,
    #         main_word="egoísta",
    #         related_words=["altruísta", "generoso", "solidário"],
    #         context_tip="Contrário de individualista"
    #     )
    #     logging.info(f"Created new context: {context}")
    # else:
    #     logging.info("'egoísta' context already exists. Skipping creation.")
    #
    #
    # logging.info("\nListing all contexts for 'egoísta':")
    # contexts = await db.list_antonyms_contexts(main_word="egoísta")
    # for ctx in contexts:
    #     logging.info(f"Found: {ctx}")
    #
    # logging.info("Script finished.")


if __name__ == "__main__":
    asyncio.run(main())