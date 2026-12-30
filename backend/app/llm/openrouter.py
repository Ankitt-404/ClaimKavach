import os
from functools import lru_cache

from openai import APIConnectionError, APITimeoutError, OpenAI, RateLimitError, APIStatusError

from app.llm.client import LlmRateLimitedError, LlmProviderError
import logging

logger = logging.getLogger(__name__)
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


@lru_cache(maxsize=1)
def _get_openrouter_client() -> OpenAI:
    # max_retries=0: retries are done (and counted) by LlmClient
    return OpenAI(
        base_url=OPENROUTER_BASE_URL,
        api_key=os.environ["OPENROUTER_API_KEY"],
        max_retries=0,
    )


def send_to_openrouter(model, messages, response_format, timeout_seconds) -> dict:
    request_arguments = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "timeout": timeout_seconds,
    }
    if response_format is not None:
        request_arguments["response_format"] = response_format

    try:
        completion = _get_openrouter_client().chat.completions.create(**request_arguments)
    except RateLimitError as error:
        raise LlmRateLimitedError(str(error)) from error  # not retried: it would burn quota
    except (APITimeoutError, APIConnectionError) as error:
        raise TimeoutError(str(error)) from error  # retried once by LlmClient
    except APIStatusError as error:
        raise LlmProviderError(
            f"provider returned {error.status_code}: {str(error)[:150]}"
        ) from error
    if not completion.choices:
        provider_error = getattr(completion, "error", None)
        logger.warning("provider returned no choices: %s", str(provider_error)[:200])
        raise TimeoutError("provider returned no choices")  # retried like a timeout

    usage = completion.usage
    return {
        "content": completion.choices[0].message.content or "",
        "prompt_tokens": usage.prompt_tokens if usage else 0,
        "completion_tokens": usage.completion_tokens if usage else 0,
        "cost_usd": float(getattr(usage, "cost", 0) or 0),
    }