
import os
import time
import random
import logging

from uuid import uuid4
from time import perf_counter
from threading import BoundedSemaphore

import requests
from dotenv import load_dotenv

from Backend.Resilience.breakers import llm_breaker
from langsmith import traceable

load_dotenv()


# =========================================================
# LOGGING CONFIGURATION
# =========================================================

logger = logging.getLogger("uvicorn.error")

PERF_TIMING_ENABLED = (
    os.getenv(
        "PERF_TIMING_ENABLED",
        "false"
    ).lower() == "true"
)


# =========================================================
# LLM CONCURRENCY CONFIGURATION
# =========================================================

LLM_MAX_CONCURRENCY = int(
    os.getenv("LLM_MAX_CONCURRENCY", "3")
)

LLM_MAX_RETRIES = int(
    os.getenv("LLM_MAX_RETRIES", "2")
)

LLM_QUEUE_TIMEOUT = int(
    os.getenv("LLM_QUEUE_TIMEOUT", "60")
)

if LLM_MAX_CONCURRENCY < 1:
    raise ValueError(
        "LLM_MAX_CONCURRENCY must be at least 1."
    )


# =========================================================
# LLM CONCURRENCY GUARD
# =========================================================

LLM_SEMAPHORE = BoundedSemaphore(
    LLM_MAX_CONCURRENCY
)


# =========================================================
# OLLAMA CONFIGURATION
# =========================================================

OLLAMA_API_KEY = os.getenv(
    "OLLAMA_API_KEY"
)

OLLAMA_URL = (
    "https://ollama.com/api/generate"
)

OLLAMA_MODEL = (
    "gemma4:31b-cloud"
    #  "gpt-oss:20b"
)


# =========================================================
# PERFORMANCE LOGGING HELPER
# =========================================================

def log_llm_timing(
    step,
    duration_ms,
    request_id,
    **details
):
    """
    Log LLM timing information when enabled.

    The request_id identifies individual LLM calls
    when logs from concurrent users are interleaved.
    """

    if not PERF_TIMING_ENABLED:
        return

    extra = " ".join(
        f"{key}={value}"
        for key, value in details.items()
    )

    logger.info(
        "PERF step=%s duration_ms=%.2f "
        "request_id=%s %s",
        step,
        duration_ms,
        request_id,
        extra
    )


# =========================================================
# LLM GENERATION
# =========================================================
@traceable
def generate_llm_response(
    system_prompt: str,
    user_prompt: str
):
    """
    Generate an LLM response through Ollama Cloud.

    Protections:
    - BoundedSemaphore concurrency control
    - Queue timeout
    - Circuit breaker
    - Bounded retries
    - Exponential backoff with jitter

    Performance measurements:
    - llm_queue_wait
    - ollama_http
    - llm_retry_backoff
    - llm_total
    """

    if not OLLAMA_API_KEY:
        raise RuntimeError(
            "OLLAMA_API_KEY is not configured."
        )

    # Unique ID for correlating concurrent LLM logs.
    request_id = uuid4().hex[:12]

    total_start = perf_counter()

    acquired = False

    payload = {
        "model": OLLAMA_MODEL,
        "system": system_prompt,
        "prompt": user_prompt,
        "stream": False
    }

    headers = {
        "Authorization": f"Bearer {OLLAMA_API_KEY}",
        "Content-Type": "application/json"
    }

    try:

        # =================================================
        # 1. MEASURE SEMAPHORE WAIT TIME
        # =================================================

        queue_start = perf_counter()

        acquired = LLM_SEMAPHORE.acquire(
            timeout=LLM_QUEUE_TIMEOUT
        )

        queue_wait_ms = (
            perf_counter() - queue_start
        ) * 1000

        log_llm_timing(
            step="llm_queue_wait",
            duration_ms=queue_wait_ms,
            request_id=request_id,
            acquired=acquired
        )

        if not acquired:
            raise RuntimeError(
                "LLM request queue timeout. "
                "No concurrency slot became available."
            )

        # =================================================
        # 2. OLLAMA REQUEST WITH RETRIES
        # =================================================

        for attempt in range(
            LLM_MAX_RETRIES + 1
        ):

            try:

                # -----------------------------------------
                # MEASURE ACTUAL OLLAMA HTTP TIME
                # -----------------------------------------

                http_start = perf_counter()
                response = None

                try:

                    response = llm_breaker.call(
                        requests.post,
                        OLLAMA_URL,
                        json=payload,
                        headers=headers,
                        timeout=200
                    )

                finally:

                    http_duration_ms = (
                        perf_counter() - http_start
                    ) * 1000

                    log_llm_timing(
                        step="ollama_http",
                        duration_ms=http_duration_ms,
                        request_id=request_id,
                        attempt=attempt + 1,
                        status_code=(
                            response.status_code
                            if response is not None
                            else "exception"
                        )
                    )

                # =========================================
                # 3. HANDLE PROVIDER RATE LIMIT
                # =========================================

                if response.status_code == 429:

                    if attempt >= LLM_MAX_RETRIES:
                        response.raise_for_status()

                    retry_after = response.headers.get(
                        "Retry-After"
                    )

                    if (
                        retry_after
                        and retry_after.isdigit()
                    ):

                        delay = float(retry_after)

                    else:

                        delay = (
                            (2 ** attempt)
                            + random.uniform(0.1, 0.5)
                        )

                    log_llm_timing(
                        step="llm_retry_backoff",
                        duration_ms=delay * 1000,
                        request_id=request_id,
                        attempt=attempt + 1,
                        reason="429",
                        measurement="scheduled"
                    )

                    time.sleep(delay)

                    continue

                # =========================================
                # 4. VALIDATE HTTP RESPONSE
                # =========================================

                response.raise_for_status()

                # =========================================
                # 5. PARSE GENERATED RESPONSE
                # =========================================

                data = response.json()

                generated_text = data.get(
                    "response"
                )

                if not generated_text:
                    raise RuntimeError(
                        "Ollama returned an empty response."
                    )

                return generated_text

            # =============================================
            # 6. NETWORK / HTTP EXCEPTION HANDLING
            # =============================================

            except requests.RequestException as e:

                if attempt < LLM_MAX_RETRIES:

                    delay = (
                        (2 ** attempt)
                        + random.uniform(0.1, 0.5)
                    )

                    log_llm_timing(
                        step="llm_retry_backoff",
                        duration_ms=delay * 1000,
                        request_id=request_id,
                        attempt=attempt + 1,
                        reason=type(e).__name__,
                        measurement="scheduled"
                    )

                    time.sleep(delay)

                    continue

                raise RuntimeError(
                    f"Ollama request failed: {e}"
                ) from e

            except (
                KeyError,
                TypeError,
                ValueError
            ) as e:

                raise RuntimeError(
                    f"Invalid Ollama response: {e}"
                ) from e

        raise RuntimeError(
            "Ollama request failed after "
            "all retry attempts."
        )

    finally:

        # =================================================
        # 7. RELEASE SEMAPHORE
        # =================================================

        if acquired:
            LLM_SEMAPHORE.release()

        # =================================================
        # 8. MEASURE TOTAL LLM TIME
        # =================================================

        total_duration_ms = (
            perf_counter() - total_start
        ) * 1000

        log_llm_timing(
            step="llm_total",
            duration_ms=total_duration_ms,
            request_id=request_id
        )


#
# import os
# import time
# import random
# import logging
#
# from uuid import uuid4
# from time import perf_counter
# from threading import BoundedSemaphore
#
# from dotenv import load_dotenv
# from openai import (
#     OpenAI,
#     APIConnectionError,
#     APITimeoutError,
#     APIStatusError,
# )
#
# from Backend.Resilience.breakers import llm_breaker
# from langsmith import traceable
#
#
# load_dotenv()
#
#
# # =========================================================
# # LOGGING CONFIGURATION
# # =========================================================
#
# logger = logging.getLogger("uvicorn.error")
#
# PERF_TIMING_ENABLED = (
#     os.getenv("PERF_TIMING_ENABLED", "false").lower() == "true"
# )
#
#
# # =========================================================
# # LLM CONCURRENCY CONFIGURATION
# # =========================================================
#
# LLM_MAX_CONCURRENCY = int(
#     os.getenv("LLM_MAX_CONCURRENCY", "3")
# )
#
# LLM_MAX_RETRIES = int(
#     os.getenv("LLM_MAX_RETRIES", "2")
# )
#
# LLM_QUEUE_TIMEOUT = int(
#     os.getenv("LLM_QUEUE_TIMEOUT", "60")
# )
#
# if LLM_MAX_CONCURRENCY < 1:
#     raise ValueError(
#         "LLM_MAX_CONCURRENCY must be at least 1."
#     )
#
#
# # =========================================================
# # LLM CONCURRENCY GUARD
# # =========================================================
#
# LLM_SEMAPHORE = BoundedSemaphore(
#     LLM_MAX_CONCURRENCY
# )
#
#
# # =========================================================
# # MODAL CONFIGURATION
# # =========================================================
#
# MODAL_TOKEN_ID = os.getenv(
#     "MODAL_TOKEN_ID"
# )
#
# MODAL_TOKEN_SECRET = os.getenv(
#     "MODAL_TOKEN_SECRET"
# )
#
# MODAL_BASE_URL = os.getenv(
#     "MODAL_BASE_URL",
#     "https://belloprincewill--ep-glm-5-3-server.us-west.modal.direct/v1"
# )
#
# MODAL_MODEL = os.getenv(
#     "MODAL_MODEL",
#     "zai-org/GLM-5.3"
# )
#
#
# # =========================================================
# # OPENAI CLIENT CONFIGURATION
# # =========================================================
#
# modal_client = None
#
# if MODAL_TOKEN_ID and MODAL_TOKEN_SECRET:
#
#     modal_api_key = (
#         f"{MODAL_TOKEN_ID}.{MODAL_TOKEN_SECRET}"
#     )
#
#     modal_client = OpenAI(
#         base_url=MODAL_BASE_URL,
#         api_key=modal_api_key,
#         timeout=200.0,
#
#         # Disable SDK retries.
#         # Our own retry mechanism handles failures.
#         max_retries=0
#     )
#
#
# # =========================================================
# # PERFORMANCE LOGGING HELPER
# # =========================================================
#
# def log_llm_timing(
#     step,
#     duration_ms,
#     request_id,
#     **details
# ):
#     """
#     Log LLM timing information when enabled.
#     The request_id identifies individual LLM calls
#     when logs from concurrent users are interleaved.
#     """
#
#     if not PERF_TIMING_ENABLED:
#         return
#
#     extra = " ".join(
#         f"{key}={value}"
#         for key, value in details.items()
#     )
#
#     logger.info(
#         "PERF step=%s duration_ms=%.2f "
#         "request_id=%s %s",
#         step,
#         duration_ms,
#         request_id,
#         extra
#     )
#
#
# # =========================================================
# # RETRY DELAY HELPER
# # =========================================================
#
# def get_retry_delay(attempt, retry_after=None):
#
#     if retry_after:
#
#         try:
#             return max(0.0, float(retry_after))
#         except (TypeError, ValueError):
#             pass
#
#     return (
#         (2 ** attempt)
#         + random.uniform(0.1, 0.5)
#     )
#
#
# # =========================================================
# # LLM GENERATION
# # =========================================================
# request_id = str(uuid4())
#
# logger.info(
#     "LLM FUNCTION CALLED | request_id=%s | time=%s",
#     request_id,
#     time.time()
# )
# @traceable
# def generate_llm_response(
#     system_prompt: str,
#     user_prompt: str
# ):
#     """
#     Generate an LLM response through Modal.
#
#     Protections:
#     - BoundedSemaphore concurrency control
#     - Queue timeout
#     - Circuit breaker
#     - Bounded retries
#     - Exponential backoff with jitter
#
#     Performance measurements:
#     - llm_queue_wait
#     - modal_http
#     - llm_retry_backoff
#     - llm_total
#     """
#
#     if not modal_client:
#         raise RuntimeError(
#             "Modal credentials are not configured. "
#             "Check MODAL_PROXY_TOKEN_ID and "
#             "MODAL_PROXY_TOKEN_SECRET."
#         )
#
#     # Unique ID for correlating concurrent LLM logs.
#     request_id = uuid4().hex[:12]
#
#     total_start = perf_counter()
#
#     acquired = False
#
#     try:
#
#         # =================================================
#         # 1. MEASURE SEMAPHORE WAIT TIME
#         # =================================================
#
#         queue_start = perf_counter()
#
#         acquired = LLM_SEMAPHORE.acquire(
#             timeout=LLM_QUEUE_TIMEOUT
#         )
#
#         queue_wait_ms = (
#             perf_counter() - queue_start
#         ) * 1000
#
#         log_llm_timing(
#             step="llm_queue_wait",
#             duration_ms=queue_wait_ms,
#             request_id=request_id,
#             acquired=acquired
#         )
#
#         if not acquired:
#             raise RuntimeError(
#                 "LLM request queue timeout. "
#                 "No concurrency slot became available."
#             )
#
#         # =================================================
#         # 2. MODAL REQUEST WITH RETRIES
#         # =================================================
#
#         for attempt in range(
#             LLM_MAX_RETRIES + 1
#         ):
#
#             try:
#
#                 # -----------------------------------------
#                 # MEASURE ACTUAL MODAL HTTP TIME
#                 # -----------------------------------------
#
#                 http_start = perf_counter()
#
#                 completion = None
#                 logger.info(
#                     "MODAL ATTEMPT | request_id=%s | attempt=%s",
#                     request_id,
#                     attempt + 1
#                 )
#
#                 try:
#
#                     completion = llm_breaker.call(
#                         modal_client.chat.completions.create,
#
#                         model=MODAL_MODEL,
#
#                         messages=[
#                             {
#                                 "role": "system",
#                                 "content": system_prompt
#                             },
#                             {
#                                 "role": "user",
#                                 "content": user_prompt
#                             }
#                         ],
#
#                         temperature=0.3,
#                         max_tokens=2048,
#                         top_p=0.9,
#                         stream=False,
#
#                         extra_body={
#                             "reasoning_effort": "none"
#                         }
#                     )
#
#                 finally:
#
#                     http_duration_ms = (
#                         perf_counter() - http_start
#                     ) * 1000
#
#                     log_llm_timing(
#                         step="modal_http",
#                         duration_ms=http_duration_ms,
#                         request_id=request_id,
#                         attempt=attempt + 1,
#                         status_code=(
#                             200
#                             if completion is not None
#                             else "exception"
#                         )
#                     )
#
#                 # =========================================
#                 # 3. PARSE GENERATED RESPONSE
#                 # =========================================
#
#                 if not completion.choices:
#                     raise RuntimeError(
#                         "Modal returned no completion choices."
#                     )
#
#                 generated_text = (
#                     completion.choices[0].message.content
#                 )
#
#                 if not generated_text:
#                     raise RuntimeError(
#                         "Modal returned an empty response."
#                     )
#
#                 return generated_text
#
#             # =============================================
#             # 4. NETWORK / TIMEOUT EXCEPTION HANDLING
#             # =============================================
#
#             except (
#                 APIConnectionError,
#                 APITimeoutError
#             ) as e:
#
#                 if attempt < LLM_MAX_RETRIES:
#
#                     delay = get_retry_delay(attempt)
#
#                     log_llm_timing(
#                         step="llm_retry_backoff",
#                         duration_ms=delay * 1000,
#                         request_id=request_id,
#                         attempt=attempt + 1,
#                         reason=type(e).__name__,
#                         measurement="scheduled"
#                     )
#
#                     time.sleep(delay)
#
#                     continue
#
#                 raise RuntimeError(
#                     f"Modal connection failed: {e}"
#                 ) from e
#
#             # =============================================
#             # 5. HTTP ERROR HANDLING
#             # =============================================
#
#             except APIStatusError as e:
#                 logger.error(
#                     "MODAL ERROR | status=%s | body=%s | headers=%s",
#                     e.status_code,
#                     e.response.text,
#                     dict(e.response.headers)
#                 )
#
#                 status_code = e.status_code
#
#                 # Retry rate limits and server errors.
#                 if (
#                     status_code == 429
#                     or status_code >= 500
#                 ):
#
#                     if attempt < LLM_MAX_RETRIES:
#
#                         retry_after = (
#                             e.response.headers.get(
#                                 "Retry-After"
#                             )
#                         )
#
#                         delay = get_retry_delay(
#                             attempt,
#                             retry_after
#                         )
#
#                         log_llm_timing(
#                             step="llm_retry_backoff",
#                             duration_ms=delay * 1000,
#                             request_id=request_id,
#                             attempt=attempt + 1,
#                             reason=status_code,
#                             measurement="scheduled"
#                         )
#
#                         time.sleep(delay)
#
#                         continue
#
#                 # Do not retry authentication errors,
#                 # invalid requests or other client errors.
#                 raise RuntimeError(
#                     f"Modal API request failed "
#                     f"(HTTP {status_code}): {e}"
#                 ) from e
#
#         raise RuntimeError(
#             "Modal request failed after "
#             "all retry attempts."
#         )
#
#     finally:
#
#         # =================================================
#         # 6. RELEASE SEMAPHORE
#         # =================================================
#
#         if acquired:
#             LLM_SEMAPHORE.release()
#
#         # =================================================
#         # 7. MEASURE TOTAL LLM TIME
#         # =================================================
#
#         total_duration_ms = (
#             perf_counter() - total_start
#         ) * 1000
#
#         log_llm_timing(
#             step="llm_total",
#             duration_ms=total_duration_ms,
#             request_id=request_id
#         )
