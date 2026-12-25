import httpcore
import pytest

from app.config import Settings
from app.errors import AppError
from app.sarvam import CONNECT_SECONDS, SarvamClient


def test_a_hanging_connection_is_given_up_early_and_tried_again(monkeypatch):
    waits = []

    def hang(self, host, port, timeout=None, **kw):
        waits.append(timeout)
        raise httpcore.ConnectTimeout()
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", hang)
    monkeypatch.setattr(httpcore.SyncBackend, "sleep", lambda self, seconds: None)
    client = SarvamClient(Settings(api_key="test-key"))
    for call in (lambda: client.translate("hi", "en-IN", "hi-IN"), lambda: client.embed(["hi"])):
        waits.clear()
        with pytest.raises(AppError) as e:
            call()
        assert e.value.code == "sarvam_unreachable" and waits == [CONNECT_SECONDS] * 4
