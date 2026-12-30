from types import SimpleNamespace

import pytest

from app.llm import openrouter


def test_a_response_without_choices_is_treated_as_no_answer(monkeypatch):
    empty_completion = SimpleNamespace(
        choices=None, usage=None, error={"message": "provider busy"}
    )
    fake_openai_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=lambda **request_arguments: empty_completion)
        )
    )
    monkeypatch.setattr(openrouter, "_get_openrouter_client", lambda: fake_openai_client)
    with pytest.raises(TimeoutError, match="no choices"):
        openrouter.send_to_openrouter("any-model", [], None, 5)