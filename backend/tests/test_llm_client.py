import fakeredis
import pytest
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from app.llm.client import (
    LlmClient,
    LlmRateLimitedError,
    LlmTimeoutError,
    CassetteMissingError,
    MalformedOutputError,
    SpendCapExceededError,

)

MESSAGES = [{"role": "user", "content": "hello"}]
GOOD_RESPONSE = {
    "content": '{"answer": "ok"}',
    "prompt_tokens": 10,
    "completion_tokens": 5,
    "cost_usd": 0.0,
}


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str


def make_api_call(queued_items):
    remaining_items = list(queued_items)
    api_call_log = []

    def api_call(model, messages, response_format, timeout_seconds):
        api_call_log.append(messages)
        next_item = remaining_items.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item

    api_call.log = api_call_log
    return api_call


def make_client(cassette_directory, api_call, mode="live", **limit_overrides):
    return LlmClient(
        redis_client=fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True),
        model="test/model:free",
        mode=mode,
        cassette_directory=cassette_directory,
        api_call=api_call,
        sleep_function=lambda seconds: None,
        **limit_overrides,
    )


def count_events(database_session, claim_id, event_type) -> int:
    return database_session.execute(
        text("SELECT COUNT(*) FROM claim_events WHERE claim_id = :claim_id AND event_type = :event_type"),
        {"claim_id": claim_id, "event_type": event_type},
    ).scalar_one()


def test_live_call_returns_content_and_writes_event(database_session, new_claim_id, tmp_path):
    client = make_client(tmp_path, make_api_call([GOOD_RESPONSE]))
    llm_result = client.complete(database_session, new_claim_id, MESSAGES)
    assert llm_result.content == GOOD_RESPONSE["content"]
    assert count_events(database_session, new_claim_id, "model_call") == 1


def test_record_then_replay_makes_no_second_request(database_session, new_claim_id, tmp_path):
    recording_api = make_api_call([GOOD_RESPONSE])
    recording_client = make_client(tmp_path, recording_api, mode="record")
    first_result = recording_client.complete(database_session, new_claim_id, MESSAGES)

    replay_client = LlmClient(
        redis_client=None, model="ignored", mode="replay", cassette_directory=tmp_path
    )
    second_result = replay_client.complete(database_session, new_claim_id, MESSAGES)

    assert second_result.content == first_result.content
    assert second_result.from_cassette
    assert len(recording_api.log) == 1
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_replay_without_recording_fails_loudly(database_session, new_claim_id, tmp_path):
    replay_client = LlmClient(
        redis_client=None, model="ignored", mode="replay", cassette_directory=tmp_path
    )
    with pytest.raises(CassetteMissingError):
        replay_client.complete(database_session, new_claim_id, MESSAGES)
    assert count_events(database_session, new_claim_id, "model_call_failed") == 1


def test_per_claim_call_cap(database_session, new_claim_id, tmp_path):
    api_call = make_api_call([GOOD_RESPONSE, GOOD_RESPONSE, GOOD_RESPONSE])
    client = make_client(tmp_path, api_call, max_calls_per_claim=2)
    client.complete(database_session, new_claim_id, MESSAGES)
    client.complete(database_session, new_claim_id, MESSAGES)
    with pytest.raises(SpendCapExceededError):
        client.complete(database_session, new_claim_id, MESSAGES)
    assert len(api_call.log) == 2


def test_daily_call_cap(database_session, new_claim_id, tmp_path):
    api_call = make_api_call([GOOD_RESPONSE, GOOD_RESPONSE])
    client = make_client(tmp_path, api_call, max_calls_per_day=1)
    client.complete(database_session, new_claim_id, MESSAGES)
    with pytest.raises(SpendCapExceededError):
        client.complete(database_session, new_claim_id, MESSAGES)
    assert len(api_call.log) == 1


def test_cost_cap(database_session, new_claim_id, tmp_path):
    expensive_response = {**GOOD_RESPONSE, "cost_usd": 0.06}
    api_call = make_api_call([expensive_response, GOOD_RESPONSE])
    client = make_client(tmp_path, api_call, max_cost_per_claim_usd=0.05)
    client.complete(database_session, new_claim_id, MESSAGES)
    with pytest.raises(SpendCapExceededError):
        client.complete(database_session, new_claim_id, MESSAGES)
    assert len(api_call.log) == 1


def test_timeout_is_retried_once_then_succeeds(database_session, new_claim_id, tmp_path):
    api_call = make_api_call([TimeoutError(), GOOD_RESPONSE])
    client = make_client(tmp_path, api_call)
    llm_result = client.complete(database_session, new_claim_id, MESSAGES)
    assert llm_result.content == GOOD_RESPONSE["content"]
    assert len(api_call.log) == 2


def test_repeated_timeouts_raise_and_count_against_cap(database_session, new_claim_id, tmp_path):
    api_call = make_api_call([TimeoutError(), TimeoutError()])
    client = make_client(tmp_path, api_call, max_calls_per_claim=2)
    with pytest.raises(LlmTimeoutError):
        client.complete(database_session, new_claim_id, MESSAGES)
    with pytest.raises(SpendCapExceededError):
        client.complete(database_session, new_claim_id, MESSAGES)
    assert len(api_call.log) == 2


def test_rate_limit_is_not_retried(database_session, new_claim_id, tmp_path):
    api_call = make_api_call([LlmRateLimitedError("429")])
    client = make_client(tmp_path, api_call)
    with pytest.raises(LlmRateLimitedError):
        client.complete(database_session, new_claim_id, MESSAGES)
    assert len(api_call.log) == 1


def test_structured_output_is_parsed_even_with_code_fences(database_session, new_claim_id, tmp_path):
    fenced_response = {**GOOD_RESPONSE, "content": '```json\n{"answer": "ok"}\n```'}
    client = make_client(tmp_path, make_api_call([fenced_response]))
    parsed_answer = client.complete_structured(database_session, new_claim_id, MESSAGES, Answer)
    assert parsed_answer.answer == "ok"


def test_malformed_structured_output_raises(database_session, new_claim_id, tmp_path):
    bad_response = {**GOOD_RESPONSE, "content": "I think the answer is yes."}
    client = make_client(tmp_path, make_api_call([bad_response]))
    with pytest.raises(MalformedOutputError):
        client.complete_structured(database_session, new_claim_id, MESSAGES, Answer)
    assert count_events(database_session, new_claim_id, "model_call_failed") == 1