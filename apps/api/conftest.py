import pytest

from mushroom_api import inference


@pytest.fixture(autouse=True)
def no_live_speaker_check(monkeypatch):
    """Keep tests off the model. A mismatched speaker stays withheld unless a test says otherwise."""
    monkeypatch.setattr(inference, "only_describes", lambda *_: False)
