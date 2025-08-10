import json
import logging
import os
import sys
import time
from typing import Dict, Any, Optional, List

import redis
from openai import OpenAI

# --- Configuration ---
CONFIG = {
    "REDIS_HOST": "localhost",
    "REDIS_PORT": 6379,
    "REDIS_DB": 0,
    "KEY_PATTERN": "antonyms_context:*",
    "REDIS_SCAN_COUNT": 500,
    "MAX_REQUESTS_PER_BATCH": 1000,
    "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY"),
    "OPENAI_MODEL": "gpt-4o-mini",
    "BATCH_INPUT_FILE_PREFIX": "batch_input_part",
    "BATCH_COMPLETION_TIMEOUT": 24 * 60 * 60,
    "PRICING_INFO": {
        "gpt-4o-mini": {"input_per_mtok": 0.15, "output_per_mtok": 0.60}
    }
}

# --- Logging Setup ---
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] - %(message)s", stream=sys.stdout)

# --- OpenAI Client Initialization ---
if not CONFIG["OPENAI_API_KEY"]:
    logging.error("FATAL: OPENAI_API_KEY environment variable not set.")
    sys.exit(1)
client = OpenAI(api_key=CONFIG["OPENAI_API_KEY"])


def connect_to_redis() -> Optional[redis.Redis]:
    """Establishes a connection to Redis."""
    try:
        r = redis.Redis(host=CONFIG["REDIS_HOST"], port=CONFIG["REDIS_PORT"], db=CONFIG["REDIS_DB"],
                        decode_responses=True)
        r.ping()
        logging.info(f"✅ Successfully connected to Redis at {CONFIG['REDIS_HOST']}:{CONFIG['REDIS_PORT']}")
        return r
    except redis.exceptions.ConnectionError as e:
        logging.error(f"FATAL: Could not connect to Redis: {e}")
        return None


def generate_api_request(entry: Dict[str, Any], model: str) -> Dict[str, Any]:
    """Generates the dictionary for a single API call."""
    system_prompt = (
        "- Você é um especialista em linguística e lexicografia (Português do Brasil).\n"
        "- Sua tarefa é receber dados de um verbete de antônimos, enriquecê-los e retornar um objeto JSON completo.\n"
        "- O input será um texto simples com chaves e valores.\n"
        "- REGRAS DA SUA RESPOSTA:\n"
        "  1. Melhore ou crie um 'context_tip' conciso e informativo.\n"
        "  2. Garanta que 'related_words' contenha pelo menos três antônimos relevantes.\n"
        "  3. Garanta que as 'related_words' estejam ordenadas de acordo com a relevância diante da 'main_word'.\n"
        "  4. Sua saída DEVE SER APENAS O OBJETO JSON COMPLETO E ATUALIZADO. Não inclua markdown ou comentários."
    )
    user_content = (
        f"id: {entry.get('id')}\n"
        f"main_word: {entry.get('main_word')}\n"
        f"related_words: {entry.get('related_words', [])}\n"
        f"context_tip: {entry.get('context_tip')}"
    )
    return {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user",
             "content": "id: 17720\nmain_word: duro\nrelated_words: ['fácil', 'suportável']\ncontext_tip: None"},
            {"role": "assistant",
             "content": '{"id": 17720, "context_tip": "Contrário de árduo e custoso", "context_number": 2, "main_word": "duro", "related_words": ["fácil", "suportável", "tolerável", "aceitável", "leve", "tranquilo"]}'},
            {"role": "user", "content": user_content}
        ]
    }


def fetch_entries_to_process(redis_conn: redis.Redis) -> List[Dict[str, Any]]:
    """Fetches all keys from Redis and filters them, returning a list of entries that need processing."""
    logging.info(f"Scanning all Redis keys matching '{CONFIG['KEY_PATTERN']}' to build a complete work list...")
    entries_to_process = []
    total_scanned = 0
    for key in redis_conn.scan_iter(CONFIG['KEY_PATTERN'], count=CONFIG['REDIS_SCAN_COUNT']):
        total_scanned += 1
        try:
            if redis_conn.type(key) != 'ReJSON-RL':
                continue
            doc_as_dict = redis_conn.json().get(key, '$')[0]
            if not doc_as_dict:
                continue

            # **MODIFIED**: Only add entries that need enrichment to the list.
            entry_id = doc_as_dict.get('id') or doc_as_dict.get('antonyms_context_id')
            if not entry_id:
                logging.warning(f"⚠️ Skipping key {key} due to missing 'id' or 'antonyms_context_id' field.")
                continue
            doc_as_dict['id'] = entry_id  # Standardize
            entries_to_process.append(doc_as_dict)

        except Exception as e:
            logging.warning(f"⚠️ Could not process key {key}: {e}")

    logging.info(f"Scanned {total_scanned} keys. Found {len(entries_to_process)} total entries to enrich.")
    return entries_to_process


def create_single_batch_file(entries_chunk: List[Dict[str, Any]], file_path: str):
    """Creates a single JSONL file for a given chunk of entries."""
    requests_to_write = []
    for entry in entries_chunk:
        custom_id = f"entry-{entry['id']}"
        body = generate_api_request(entry, CONFIG["OPENAI_MODEL"])
        requests_to_write.append(
            {"custom_id": custom_id, "method": "POST", "url": "/v1/chat/completions", "body": body})

    try:
        with open(file_path, "w", encoding="utf-8") as f:
            for request in requests_to_write:
                f.write(json.dumps(request) + "\n")
        logging.info(f"✅ Successfully created batch file: '{file_path}' with {len(requests_to_write)} requests.")
    except IOError as e:
        logging.error(f"FATAL: Failed to write batch file '{file_path}': {e}")
        sys.exit(1)


def estimate_cost(num_requests: int):
    """Provides a rough cost estimation for a given number of requests."""
    avg_prompt_tokens, avg_completion_tokens = 250, 100
    pricing = CONFIG["PRICING_INFO"].get(CONFIG["OPENAI_MODEL"])
    if not pricing: return
    cost = (((num_requests * avg_prompt_tokens / 1_000_000) * pricing["input_per_mtok"]) +
            ((num_requests * avg_completion_tokens / 1_000_000) * pricing["output_per_mtok"])) * 0.5
    return cost


def run_batch_process(file_path: str) -> Optional[Any]:
    """Uploads a single batch file, creates the job, and monitors it."""
    try:
        logging.info(f"Uploading batch file '{file_path}' to OpenAI...")
        with open(file_path, "rb") as f:
            batch_file = client.files.create(file=f, purpose="batch")
        logging.info(f"✅ File uploaded. ID: {batch_file.id}")

        logging.info("Creating batch job...")
        batch_job = client.batches.create(input_file_id=batch_file.id, endpoint="/v1/chat/completions",
                                          completion_window="24h")
        logging.info(f"✅ Batch job created. ID: {batch_job.id}. Monitoring...")

        start_time = time.time()
        while time.time() - start_time <= CONFIG["BATCH_COMPLETION_TIMEOUT"]:
            batch_job_status = client.batches.retrieve(batch_job.id)
            status = batch_job_status.status
            if status == "completed":
                logging.info(f"✅ Batch job {batch_job.id} completed!")
                return batch_job_status
            elif status in ["failed", "cancelled", "expired"]:
                logging.error(f"❌ Batch job {batch_job.id} ended with status: '{status}'.")
                if batch_job_status.errors and batch_job_status.errors.data:
                    logging.error("--- OpenAI Batch Errors ---")
                    for error in batch_job_status.errors.data:
                        logging.error(f"  - Code: {error.code}, Message: {error.message}, Line: {error.line}")
                    logging.error("---------------------------")
                return None
            logging.info(
                f"Current status for batch {batch_job.id}: '{status}' (elapsed: {int(time.time() - start_time)}s)")
            time.sleep(60)
        else:
            logging.error(f"❌ Batch job {batch_job.id} timed out.")
            return None
    except Exception as e:
        logging.error(f"❌ An unhandled exception occurred during batch process for {file_path}: {e}")
        return None


def process_batch_results(batch_job_status: Any, redis_conn: redis.Redis):
    """Downloads batch results and updates the Redis database."""
    if not batch_job_status or not batch_job_status.output_file_id:
        logging.error("No output file ID found in completed batch status. Cannot process results.")
        return 0, 0
    try:
        result_content = client.files.content(batch_job_status.output_file_id).read().decode("utf-8")
        results = result_content.strip().split("\n")
        updated_count, failed_count = 0, 0
        for line in results:
            try:
                result_item = json.loads(line)
                response_body = result_item.get('response', {}).get('body', {})
                if not response_body:
                    failed_count += 1
                    continue
                enriched_object = json.loads(response_body['choices'][0]['message']['content'])
                original_id = enriched_object.get('id') or enriched_object.get('antonyms_context_id')
                if not original_id:
                    failed_count += 1
                    continue
                redis_key = f"antonyms_context:{original_id}"
                redis_conn.json().set(redis_key, '$', enriched_object)
                updated_count += 1
            except (json.JSONDecodeError, KeyError, IndexError) as e:
                logging.warning(f"⚠️ Failed to parse result line or update Redis: {e} - Line: '{line[:100]}...'")
                failed_count += 1
        return updated_count, failed_count
    except Exception as e:
        logging.error(f"❌ An error occurred while processing results: {e}")
        return 0, 0


def main():
    """Main function to orchestrate the entire enrichment process in sequential chunks."""
    redis_conn = connect_to_redis()
    if not redis_conn:
        sys.exit(1)

    all_entries = fetch_entries_to_process(redis_conn)
    if not all_entries:
        sys.exit(0)

    # **NEW**: Chunk the list of all entries into smaller lists.
    max_per_batch = CONFIG['MAX_REQUESTS_PER_BATCH']
    chunks = [all_entries[i:i + max_per_batch] for i in range(0, len(all_entries), max_per_batch)]

    total_cost = estimate_cost(len(all_entries))
    logging.info(f"The total work will be split into {len(chunks)} sequential batches.")
    logging.info(f"Estimated total cost for all batches: ${total_cost:.4f}")
    proceed = input("Do you want to proceed with the entire operation? (yes/no): ").lower().strip()
    if proceed != 'yes':
        logging.info("Operation cancelled by user.")
        sys.exit(0)

    total_updated, total_failed = 0, 0
    for i, chunk in enumerate(chunks):
        batch_num = i + 1
        logging.info(f"--- Starting processing for batch {batch_num} of {len(chunks)} ---")

        file_path = f"{CONFIG['BATCH_INPUT_FILE_PREFIX']}_{batch_num}.jsonl"
        create_single_batch_file(chunk, file_path)

        batch_status = run_batch_process(file_path)

        if batch_status:
            updated, failed = process_batch_results(batch_status, redis_conn)
            total_updated += updated
            total_failed += failed
            logging.info(f"Batch {batch_num} summary: {updated} updated, {failed} failed.")
        else:
            logging.error(f"Batch {batch_num} failed to complete. Stopping operation.")
            break  # Stop processing if a batch fails catastrophically

    logging.info("--- Final Summary ---")
    logging.info(f"✅ Total entries successfully updated: {total_updated}")
    logging.info(f"❌ Total entries failed: {total_failed}")
    logging.info("---------------------")


if __name__ == "__main__":
    main()