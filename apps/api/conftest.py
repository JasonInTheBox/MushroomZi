import pytest

from mushroom_api import inference


@pytest.fixture(autouse=True)
def no_live_follow_up_checks(monkeypatch):
    """Keep tests off the model. A mismatched speaker stays withheld, no detail counts as invented and
    a follow-up question is used as asked."""
    monkeypatch.setattr(inference, "standalone_question", lambda question, *_: question)
    monkeypatch.setattr(inference, "only_describes", lambda *_: False)
    monkeypatch.setattr(inference, "invents_detail", lambda *_: False)
