# enrich_antonyms_openai.py
# Single-request pipeline with strict ordering & resume support.
# - Processes EXACTLY one request at a time (no threads)
# - Sorts Redis keys in ascending antonyms_context:{id} order
# - Resume options: --start-id, --start-index, and --resume-from/--save-resume
# - Still includes robust 429/5xx retry with jitter and Retry-After hints
# - Gentle client-side TPM gating so we go as fast as allowed without bursting
#
# Requires: enrich_config.py in the same directory.

import argparse
import json
import logging
import os
import random
import re
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

import redis
from redis.exceptions import ResponseError
from tqdm import tqdm

from openai import APIError

from enrich_config import CONFIG, STATIC_PREFIX_MESSAGES, STATIC_PREFIX_FINGERPRINT, client

# ----------------------------
# Helpers: ordering & parsing
# ----------------------------

_KEY_RE = re.compile(r"^antonyms_context:(\d+)$")

def _key_id(key: str) -> Optional[int]:
    m = _KEY_RE.match(key)
    return int(m.group(1)) if m else None


# ----------------------------
# Minimal rate limit + retries
# ----------------------------

def _env_int(name: str, default: int) -> int:
    try:
        v = int(os.getenv(name, "")) if os.getenv(name) else default
        return v if v > 0 else default
    except Exception:
        return default


class _TokenDrip:
    """Simple 1-worker token-per-minute gate to avoid 429 (TPM).
       With one request at a time, this ensures we never exceed TPM while
       sleeping *only* as long as needed. Defaults can be tuned via env:
       OPENAI_TPM_LIMIT, OPENAI_RPM_LIMIT.
    """
    def __init__(self, tpm_limit: int, rpm_limit: int):
        self.tpm = max(1, tpm_limit)
        self.rpm = max(1, rpm_limit)
        self.lock = threading.Lock()
        self.last_refill = time.monotonic()
        self.tokens = float(self.tpm)
        self.reqs = float(self.rpm)
        # Moving estimate of tokens per call; start conservative then learn
        self._prompt_ma = 900
        self._completion_ma = 180
        self._alpha = 0.15

    def update_estimates(self, prompt: int, completion: int):
        with self.lock:
            self._prompt_ma = int((1 - self._alpha) * self._prompt_ma + self._alpha * max(1, prompt))
            self._completion_ma = int((1 - self._alpha) * self._completion_ma + self._alpha * max(0, completion))

    def est_tokens(self) -> int:
        with self.lock:
            return max(1, self._prompt_ma + self._completion_ma)

    def _refill(self):
        now = time.monotonic()
        elapsed = now - self.last_refill
        if elapsed <= 0:
            return
        self.tokens = min(float(self.tpm), self.tokens + elapsed * (self.tpm / 60.0))
        self.reqs   = min(float(self.rpm), self.reqs   + elapsed * (self.rpm / 60.0))
        self.last_refill = now

    def update_tpm(self, new_tpm: int):
        if new_tpm <= 0:
            return
        with self.lock:
            self.tpm = new_tpm
            self.tokens = min(self.tokens, float(self.tpm))

    def acquire(self):
        est = self.est_tokens()
        while True:
            with self.lock:
                self._refill()
                if self.tokens >= est and self.reqs >= 1.0:
                    self.tokens -= est
                    self.reqs   -= 1.0
                    return
                # compute minimal sleep needed
                miss_tok = max(0.0, est - self.tokens)
                miss_req = max(0.0, 1.0 - self.reqs)
                need_tok = (miss_tok / (self.tpm / 60.0)) if self.tpm else 0.25
                need_req = (miss_req / (self.rpm / 60.0)) if self.rpm else 0.25
                sleep_s = max(0.02, need_tok, need_req)
            time.sleep(sleep_s)


DEFAULT_TPM = _env_int("OPENAI_TPM_LIMIT", 200_000)
DEFAULT_RPM = _env_int("OPENAI_RPM_LIMIT", 3_000)
DRIP = _TokenDrip(DEFAULT_TPM, DEFAULT_RPM)


def _parse_retry_after(e: APIError) -> Optional[float]:
    # 1) Retry-After header
    try:
        resp = getattr(e, "response", None)
        if resp and getattr(resp, "headers", None):
            ra = resp.headers.get("Retry-After") or resp.headers.get("retry-after")
            if ra:
                try:
                    return float(ra)
                except Exception:
                    pass
    except Exception:
        pass
    # 2) "Please try again in 209ms" pattern
    try:
        msg = getattr(e, "message", None) or str(e)
        m = re.search(r"try again in\s+(\d+)\s*ms", msg, re.IGNORECASE)
        if m:
            return max(0.0, int(m.group(1)) / 1000.0)
    except Exception:
        pass
    return None


def _parse_and_apply_tpm_limit(e: APIError):
    try:
        msg = getattr(e, "message", None) or str(e)
        m = re.search(r"Limit\s+(\d+)", msg)
        if m:
            new_limit = int(m.group(1))
            if new_limit > 0 and new_limit != DRIP.tpm:
                logging.warning(f"Adjusting TPM limiter to server-reported limit: {new_limit}")
                DRIP.update_tpm(new_limit)
    except Exception:
        pass


def _jitter(base: float) -> float:
    return max(0.01, base * random.uniform(0.8, 1.2))


def _call_openai_with_retries(messages: List[Dict[str, str]], idem_key: str):
    # Pre-acquire based on estimated tokens to avoid burst into 429
    DRIP.acquire()

    max_retries = 10
    base = 0.20
    last_exc = None

    for attempt in range(max_retries + 1):
        try:
            resp = client.chat.completions.create(
                model=CONFIG["OPENAI_MODEL"],
                messages=messages,
                response_format={"type": "json_object"},
                extra_body={
                    "prompt_cache_key": f"words-cache-antonyms::{CONFIG['OPENAI_MODEL']}::{STATIC_PREFIX_FINGERPRINT}",
                },
                extra_headers={"Idempotency-Key": idem_key},
                timeout=CONFIG["REQUEST_TIMEOUT"],
            )
            return resp
        except APIError as e:
            last_exc = e
            status = getattr(e, "status_code", None)
            sleep_hint = _parse_retry_after(e)

            if status == 429:
                _parse_and_apply_tpm_limit(e)

            if status in (429, 500, 502, 503, 504):
                to_sleep = _jitter(sleep_hint if sleep_hint is not None else min(10.0, base * (2 ** attempt)))
                logging.info(f"Retryable error {status}; sleeping {to_sleep:.3f}s (attempt {attempt+1}/{max_retries})")
                time.sleep(to_sleep)
                continue
            break
        except Exception as e:
            last_exc = e
            to_sleep = _jitter(min(8.0, base * (2 ** attempt)))
            logging.info(f"Transient '{e.__class__.__name__}'; sleeping {to_sleep:.3f}s (attempt {attempt+1}/{max_retries})")
            time.sleep(to_sleep)
            continue

    if isinstance(last_exc, APIError):
        raise last_exc
    raise RuntimeError(str(last_exc) if last_exc else "Unknown error")


# ---------------------------------
# Redis scanning & JSON utilities
# ---------------------------------

def connect_to_redis() -> Optional[redis.Redis]:
    try:
        r = redis.Redis(host=CONFIG["REDIS_HOST"], port=CONFIG["REDIS_PORT"], db=CONFIG["REDIS_DB"],
                        decode_responses=True)
        r.ping()
        logging.info(f"✅ Connected to Redis at {CONFIG['REDIS_HOST']}:{CONFIG['REDIS_PORT']}")
        return r
    except redis.exceptions.ConnectionError as e:
        logging.error(f"FATAL: Could not connect to Redis: {e}")
        return None


def _process_batch_with_mget(json_cmd, keys: List[str], entries: List[Dict[str, Any]]) -> None:
    if not keys:
        return
    try:
        docs = json_cmd.mget(keys, '$')
    except ResponseError:
        for k in keys:
            try:
                doc = json_cmd.get(k, '$')
            except ResponseError:
                continue
            _ingest_doc(k, doc, entries)
        return

    for k, doc in zip(keys, docs):
        _ingest_doc(k, doc, entries)


def _ingest_doc(key: str, doc_as_list: Any, entries: List[Dict[str, Any]]) -> None:
    if not doc_as_list or not isinstance(doc_as_list, list) or len(doc_as_list) == 0:
        return
    doc_as_dict = doc_as_list[0]
    if not isinstance(doc_as_dict, dict) or 'id' not in doc_as_dict or 'main_word' not in doc_as_dict:
        return
    doc_as_dict['redis_key'] = key
    # Keep the json 'id' as ground truth but we also rely on key order for stable sorting
    entries.append(doc_as_dict)


def fetch_entries_sorted(redis_conn: redis.Redis) -> List[Dict[str, Any]]:
    logging.info(f"Scanning Redis keys matching '{CONFIG['KEY_PATTERN']}'...")
    entries: List[Dict[str, Any]] = []
    json_cmd = redis_conn.json()
    batch: List[str] = []
    processed = 0
    try:
        iterator = redis_conn.scan_iter(CONFIG['KEY_PATTERN'], count=CONFIG['REDIS_SCAN_COUNT'])
        for key in iterator:
            batch.append(key)
            if len(batch) >= CONFIG['JSON_MGET_BATCH_SIZE']:
                _process_batch_with_mget(json_cmd, batch, entries)
                processed += len(batch)
                batch.clear()
        if batch:
            _process_batch_with_mget(json_cmd, batch, entries)
            processed += len(batch)
            batch.clear()
    except KeyboardInterrupt:
        logging.warning("Scan interrupted by user; proceeding with gathered items.")
    logging.info(f"Scanned {processed} keys; parsed {len(entries)} JSON docs.")

    # Sort by numeric id extracted from key
    def _sort_key(doc: Dict[str, Any]) -> Tuple[int, str]:
        k = doc.get('redis_key', '')
        kid = _key_id(k)
        return (kid if kid is not None else 10**12, k)

    entries.sort(key=_sort_key)
    return entries


def estimate_cost(num_requests: int) -> float:
    pricing = CONFIG["PRICING_INFO"].get(CONFIG["OPENAI_MODEL"])
    if not pricing or num_requests <= 0:
        return 0.0
    static_prompt_tokens = 600
    dynamic_prompt_tokens = 100
    avg_completion_tokens = 150
    first_input_cost = ((static_prompt_tokens + dynamic_prompt_tokens) / 1_000_000) * pricing["input_per_mtok"]
    first_output_cost = (avg_completion_tokens / 1_000_000) * pricing["output_per_mtok"]
    total = first_input_cost + first_output_cost
    if num_requests == 1:
        return total
    n = num_requests - 1
    cached_static_cost = (n * static_prompt_tokens / 1_000_000) * pricing["cached_input_per_mtok"]
    dynamic_cost = (n * dynamic_prompt_tokens / 1_000_000) * pricing["input_per_mtok"]
    output_cost = (n * avg_completion_tokens / 1_000_000) * pricing["output_per_mtok"]
    return total + cached_static_cost + dynamic_cost + output_cost


def process_and_update_entry(redis_conn: redis.Redis, redis_key: str, response_content: str) -> None:
    enriched_object = json.loads(response_content)
    if 'id' not in enriched_object or 'related_words' not in enriched_object:
        raise ValueError(f"Returned JSON is missing required keys: {response_content}")
    redis_conn.json().set(redis_key, '$', enriched_object)


def _build_messages_for_entry(entry: Dict[str, Any]) -> List[Dict[str, str]]:
    entry_payload = {k: v for k, v in entry.items() if k != "redis_key"}
    return list(STATIC_PREFIX_MESSAGES) + [
        {"role": "user", "content": json.dumps(entry_payload, ensure_ascii=False)}
    ]


def _extract_usage_metrics(usage: Any) -> Tuple[int, int, int]:
    if usage is None:
        return 0, 0, 0
    def _get(obj, key, default=0):
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)
    prompt_total = int(_get(usage, "prompt_tokens", 0))
    completion_tokens = int(_get(usage, "completion_tokens", 0))
    details = _get(usage, "prompt_tokens_details", None)
    prompt_cached = 0
    if details is not None:
        prompt_cached = int(_get(details, "cached_tokens", 0))
    if prompt_cached > prompt_total:
        prompt_cached = prompt_total
    return prompt_total, prompt_cached, completion_tokens


def process_single_entry(entry: Dict[str, Any], redis_conn: redis.Redis) -> Dict[str, Any]:
    redis_key = entry['redis_key']
    try:
        messages = _build_messages_for_entry(entry)
        idem_key = f"antonyms::{redis_key}"
        response = _call_openai_with_retries(messages, idem_key)
        if not response.choices or not response.choices[0].message.content:
            raise ValueError("API response was empty or invalid.")
        usage = getattr(response, "usage", None)
        prompt_total, prompt_cached, completion_tokens = _extract_usage_metrics(usage)

        # Teach our single-worker drip the real costs so sleeps are minimal
        if prompt_total or completion_tokens:
            DRIP.update_estimates(prompt_total, completion_tokens)

        if prompt_total:
            hit_pct = (prompt_cached / prompt_total * 100) if prompt_total else 0.0
            logging.info(f"[cache] {redis_key} -> prompt_cached={prompt_cached} / prompt_total={prompt_total} ({hit_pct:.1f}% hit)")
        process_and_update_entry(redis_conn, redis_key, response.choices[0].message.content)
        return {"status": "success", "key": redis_key,
                "metrics": {"prompt_total": prompt_total, "prompt_cached": prompt_cached, "completion_tokens": completion_tokens}}
    except APIError as e:
        status = getattr(e, "status_code", None)
        return {"status": "failed", "key": redis_key, "error": f"API Error {status or 'unknown'}: {getattr(e, 'message', str(e))}"}
    except Exception as e:
        return {"status": "failed", "key": redis_key, "error": str(e)}


def _add_metrics(agg: Dict[str, int], metrics: Dict[str, int]) -> None:
    agg["prompt_total"] += metrics.get("prompt_total", 0)
    agg["prompt_cached"] += metrics.get("prompt_cached", 0)
    agg["completion_tokens"] += metrics.get("completion_tokens", 0)


def _print_cache_summary(agg: Dict[str, int], successes: int) -> None:
    total_prompt = agg["prompt_total"]
    cached_prompt = agg["prompt_cached"]
    completion_tokens = agg["completion_tokens"]
    hit_rate = (cached_prompt / total_prompt * 100) if total_prompt else 0.0
    logging.info("\\n--- Cache Effectiveness Summary ---")
    logging.info(f"Successful requests: {successes}")
    logging.info(f"Prompt tokens (total): {total_prompt}")
    logging.info(f"Prompt tokens (cached): {cached_prompt} ({hit_rate:.1f}% of prompt)")
    logging.info(f"Completion tokens: {completion_tokens}")
    pricing = CONFIG["PRICING_INFO"].get(CONFIG["OPENAI_MODEL"])
    if pricing:
        input_price = pricing["input_per_mtok"]
        cached_input_price = pricing["cached_input_per_mtok"]
        saved_per_mtok = max(input_price - cached_input_price, 0)
        dollars_saved = (cached_prompt / 1_000_000) * saved_per_mtok
        logging.info(f"Estimated input cost saved due to cache: ${dollars_saved:.4f}")
    logging.info("-----------------------------------\\n")


def _apply_resume_filters(entries: List[Dict[str, Any]], start_id: Optional[int], start_index: int,
                          resume_file_in: Optional[Path]) -> List[Dict[str, Any]]:
    resume_after_id = None
    if resume_file_in and resume_file_in.exists():
        try:
            resume_after_id = int(resume_file_in.read_text().strip())
            logging.info(f"Resuming from resume file: skipping ids <= {resume_after_id}")
        except Exception:
            logging.warning(f"Could not parse resume file '{resume_file_in}'. Ignoring.")
    # Determine effective min id
    effective_min_id = start_id
    if resume_after_id is not None:
        effective_min_id = max(start_id or resume_after_id + 1, resume_after_id + 1)

    filtered: List[Dict[str, Any]] = []
    for e in entries:
        kid = _key_id(e.get('redis_key', ''))
        if kid is None:
            continue
        if effective_min_id is not None and kid < effective_min_id:
            continue
        filtered.append(e)

    if start_index > 0:
        filtered = filtered[start_index:]

    return filtered


def main():
    parser = argparse.ArgumentParser(description="Enrich antonyms (single-request mode, ordered, resumable).")
    parser.add_argument("--start-id", type=int, default=None,
                        help="Begin at this antonyms_context:{id} (inclusive).")
    parser.add_argument("--start-index", type=int, default=0,
                        help="After sorting ascending by id, skip the first N items.")
    parser.add_argument("--resume-from", type=str, default=None,
                        help="Path to a resume file that stores the last successfully processed id.")
    parser.add_argument("--save-resume", type=str, default="antonyms_resume.txt",
                        help="Path to write the last successfully processed id after each success.")
    parser.add_argument("--yes", action="store_true",
                        help="Do not ask for interactive confirmation.")
    args = parser.parse_args()

    resume_file_in = Path(args.resume_from) if args.resume_from else None
    resume_file_out = Path(args.save_resume) if args.save_resume else None

    redis_conn = connect_to_redis()
    if not redis_conn:
        sys.exit(1)

    all_entries = fetch_entries_sorted(redis_conn)
    if not all_entries:
        logging.info("No entries to process.")
        sys.exit(0)

    # Apply resume filters
    todo_entries = _apply_resume_filters(all_entries, args.start_id, args.start_index, resume_file_in)
    if not todo_entries:
        logging.info("Nothing to process after applying resume filters.")
        sys.exit(0)

    total_cost = estimate_cost(len(todo_entries))
    logging.info(f"Running in SINGLE-REQUEST mode (no concurrency). Fast as allowed by org TPM/RPM.")
    logging.info(f"Estimated total cost for {len(todo_entries)} requests using '{CONFIG['OPENAI_MODEL']}': ${total_cost:.4f}")

    if not args.yes:
        proceed = input("Proceed? (yes/no): ").lower().strip()
        if proceed != "yes":
            logging.info("Operation cancelled by user.")
            sys.exit(0)

    updated_count = 0
    failed_count = 0
    aggregate = {"prompt_total": 0, "prompt_cached": 0, "completion_tokens": 0}

    progress = tqdm(todo_entries, total=len(todo_entries), desc="Processing Entries", unit="entry")
    for entry in progress:
        result = process_single_entry(entry, redis_conn)
        if result["status"] == "success":
            updated_count += 1
            _add_metrics(aggregate, result.get("metrics", {}))
            # persist resume checkpoint with the numeric key id
            kid = _key_id(result["key"]) or entry.get("id")
            try:
                if resume_file_out:
                    resume_file_out.write_text(str(int(kid)))
            except Exception as e:
                logging.warning(f"Could not write resume file '{resume_file_out}': {e}")
        else:
            failed_count += 1
            logging.error(f"\\n❌ Failed to process key '{result['key']}': {result.get('error')}")
        progress.set_postfix(updated=updated_count, failed=failed_count)

    logging.info("\\n--- Final Summary ---")
    logging.info(f"✅ Total entries successfully updated: {updated_count}")
    logging.info(f"❌ Total entries failed: {failed_count}")
    if failed_count > 0:
        logging.warning("⚠️ Review the list of failed entries logged during the process.")
    logging.info("---------------------")
    _print_cache_summary(aggregate, updated_count)


if __name__ == "__main__":
    main()
