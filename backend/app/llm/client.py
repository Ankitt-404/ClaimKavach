import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.events import record_event

MAX_CALLS_PER_CLAIM = 12
MAX_CALLS_PER_DAY = 40  # stays under the free tier's 50 requests per day
MAX_COST_PER_CLAIM_USD = 0.10
MAX_ATTEMPTS_PER_CALL = 2
REQUEST_TIMEOUT_SECONDS = 30
DEFAULT_CASSETTE_DIRECTORY = Path(__file__).resolve().parents[2] / "tests" / "cassettes"
CLAIM_COUNTER_LIFETIME_SECONDS = 7 * 24 * 3600
DAY_COUNTER_LIFETIME_SECONDS = 2 * 24 * 3600

ApiCall = Callable[[str, list, "dict | None", int], dict]


class LlmUnavailableError(Exception):
    """The caller must fall back to rules or a human, never to a guess."""


class SpendCapExceededError(LlmUnavailableError):
    pass


class CassetteMissingError(LlmUnavailableError):
    pass


class LlmTimeoutError(LlmUnavailableError):
    pass


class LlmRateLimitedError(LlmUnavailableError):
    pass


class MalformedOutputError(LlmUnavailableError):
    pass

class LlmProviderError(LlmUnavailableError):
    pass


@dataclass(frozen=True)
class LlmResult:
    content: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    model: str
    request_hash: str
    from_cassette: bool


def strip_code_fences(raw_text: str) -> str:
    stripped_text = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", stripped_text, re.DOTALL)
    return fence_match.group(1) if fence_match else stripped_text


class LlmClient:
    def __init__(
        self,
        redis_client,
        model: str,
        mode: str = "replay",
        cassette_directory: Path = DEFAULT_CASSETTE_DIRECTORY,
        api_call: ApiCall | None = None,
        sleep_function: Callable[[float], None] = time.sleep,
        max_calls_per_claim: int = MAX_CALLS_PER_CLAIM,
        max_calls_per_day: int = MAX_CALLS_PER_DAY,
        max_cost_per_claim_usd: float = MAX_COST_PER_CLAIM_USD,
        max_attempts_per_call: int = MAX_ATTEMPTS_PER_CALL,
        timeout_seconds: int = REQUEST_TIMEOUT_SECONDS,
    ):
        if mode not in ("live", "record", "replay"):
            raise ValueError(f"unknown mode: {mode}")
        if mode != "replay" and api_call is None:
            raise ValueError("live and record modes need an api_call")
        self.redis_client = redis_client
        self.model = model
        self.mode = mode
        self.cassette_directory = Path(cassette_directory)
        self.api_call = api_call
        self.sleep_function = sleep_function
        self.max_calls_per_claim = max_calls_per_claim
        self.max_calls_per_day = max_calls_per_day
        self.max_cost_per_claim_usd = max_cost_per_claim_usd
        self.max_attempts_per_call = max_attempts_per_call
        self.timeout_seconds = timeout_seconds

    # The model is not part of the hash, so replayed tests do not depend on .env
    @staticmethod
    def _hash_request(messages: list, response_format: dict | None) -> str:
        canonical_request = json.dumps(
            {"messages": messages, "response_format": response_format},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()[:16]

    def complete(
        self,
        database_session: Session,
        claim_id: str,
        messages: list,
        response_format: dict | None = None,
    ) -> LlmResult:
        request_hash = self._hash_request(messages, response_format)
        try:
            return self._complete(
                database_session, claim_id, messages, response_format, request_hash
            )
        except LlmUnavailableError as error:
            record_event(
                database_session,
                claim_id,
                "model_call_failed",
                {"reason": type(error).__name__,"detail": str(error)[:200], "request_hash": request_hash},
            )
            raise

    def complete_structured(
        self,
        database_session: Session,
        claim_id: str,
        messages: list,
        output_model: type[BaseModel],
    ) -> BaseModel:
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": output_model.__name__,
                "strict": True,
                "schema": output_model.model_json_schema(),
            },
        }
        llm_result = self.complete(database_session, claim_id, messages, response_format)
        try:
            return output_model.model_validate_json(strip_code_fences(llm_result.content))
        except ValidationError as validation_error:
            record_event(
                database_session,
                claim_id,
                "model_call_failed",
                {"reason": "MalformedOutputError","detail": str(validation_error)[:200], "request_hash": llm_result.request_hash},
            )
            raise MalformedOutputError(str(validation_error)) from validation_error

    def _complete(self, database_session, claim_id, messages, response_format, request_hash):
        cassette_path = self.cassette_directory / f"{request_hash}.json"

        if self.mode in ("replay", "record") and cassette_path.exists():
            recorded_call = json.loads(cassette_path.read_text(encoding="utf-8"))
            return self._build_result(
                database_session,
                claim_id,
                recorded_call["response"],
                recorded_call["model"],
                request_hash,
                from_cassette=True,
            )

        if self.mode == "replay":
            raise CassetteMissingError(
                f"no recorded response for request {request_hash}; "
                "run once with LLM_MODE=record to create it"
            )

        response = self._send_with_retries(claim_id, messages, response_format)
        self._add_cost(claim_id, response.get("cost_usd", 0.0))

        if self.mode == "record":
            self.cassette_directory.mkdir(parents=True, exist_ok=True)
            cassette_path.write_text(
                json.dumps(
                    {
                        "model": self.model,
                        "messages": messages,
                        "response_format": response_format,
                        "response": response,
                    },
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

        return self._build_result(
            database_session, claim_id, response, self.model, request_hash, from_cassette=False
        )

    def _build_result(
        self, database_session, claim_id, response, model, request_hash, from_cassette
    ) -> LlmResult:
        llm_result = LlmResult(
            content=response["content"],
            prompt_tokens=response.get("prompt_tokens", 0),
            completion_tokens=response.get("completion_tokens", 0),
            cost_usd=response.get("cost_usd", 0.0),
            model=model,
            request_hash=request_hash,
            from_cassette=from_cassette,
        )
        record_event(
            database_session,
            claim_id,
            "model_call",
            {
                "model": model,
                "request_hash": request_hash,
                "from_cassette": from_cassette,
                "prompt_tokens": llm_result.prompt_tokens,
                "completion_tokens": llm_result.completion_tokens,
                "cost_usd": llm_result.cost_usd,
            },
        )
        return llm_result

    def _send_with_retries(self, claim_id, messages, response_format) -> dict:
        for attempt_number in range(1, self.max_attempts_per_call + 1):
            # every attempt is a real request, so every attempt counts against the caps
            self._reserve_call(claim_id)
            try:
                return self.api_call(self.model, messages, response_format, self.timeout_seconds)
            except TimeoutError:
                if attempt_number < self.max_attempts_per_call:
                    self.sleep_function(attempt_number)
        raise LlmTimeoutError(f"no answer after {self.max_attempts_per_call} attempts")

    def _reserve_call(self, claim_id: str) -> None:
        cost_key = f"llm:claim:{claim_id}:cost"
        claim_key = f"llm:claim:{claim_id}:calls"
        today = datetime.now(timezone.utc).date().isoformat()
        day_key = f"llm:day:{today}:calls"

        if float(self.redis_client.get(cost_key) or 0) >= self.max_cost_per_claim_usd:
            raise SpendCapExceededError("per-claim cost cap reached")

        day_calls = self.redis_client.incr(day_key)
        self.redis_client.expire(day_key, DAY_COUNTER_LIFETIME_SECONDS)
        if day_calls > self.max_calls_per_day:
            self.redis_client.decr(day_key)
            raise SpendCapExceededError("daily call cap reached")

        claim_calls = self.redis_client.incr(claim_key)
        self.redis_client.expire(claim_key, CLAIM_COUNTER_LIFETIME_SECONDS)
        if claim_calls > self.max_calls_per_claim:
            self.redis_client.decr(claim_key)
            self.redis_client.decr(day_key)
            raise SpendCapExceededError("per-claim call cap reached")

    def _add_cost(self, claim_id: str, cost_usd: float) -> None:
        if cost_usd and cost_usd > 0:
            cost_key = f"llm:claim:{claim_id}:cost"
            self.redis_client.incrbyfloat(cost_key, cost_usd)
            self.redis_client.expire(cost_key, CLAIM_COUNTER_LIFETIME_SECONDS)


def build_default_client() -> LlmClient:
    import redis

    from app.llm.openrouter import send_to_openrouter

    return LlmClient(
        redis_client=redis.Redis.from_url(
            os.environ.get("REDIS_URL", "redis://localhost:6379"), decode_responses=True
        ),
        model=os.environ.get("OPENROUTER_MODEL", "unset"),
        mode=os.environ.get("LLM_MODE", "replay"),
        api_call=send_to_openrouter,
    )