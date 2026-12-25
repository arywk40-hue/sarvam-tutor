import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import AppError
from app.main import CALL_CHARS, create_app
from app.sarvam import SarvamClient
from tests.fakes import PAGE_1, FakeSarvam, make_pdf

READY = dict(voice_api_key="secret-key", voice_org_id="org", voice_workspace_id="space", voice_agent_id="agent")
ADDRESS = "orgs/-/workspaces/-/apps/-/url?interaction_type=call"


def opened(*pages, **settings):
    sarvam = FakeSarvam()
    c = TestClient(create_app(Settings(**settings), sarvam))
    doc = c.post("/api/documents", files={"file": ("n.pdf", make_pdf(*pages or [PAGE_1]), "application/pdf")}).json()["id"]
    return c, sarvam, f"/api/documents/{doc}/call"


def client(answer):
    sarvam = SarvamClient(Settings(api_key="other-key", **READY))
    sarvam._http = httpx.Client(transport=httpx.MockTransport(answer))
    return sarvam


def test_the_browser_gets_an_address_and_never_the_key():
    c, sarvam, url = opened(**READY)
    r = c.get(f"{url}/{ADDRESS}")
    assert r.json() == {"url": "wss://calls.example/one", "reference_id": "r1"} and ("call",) in sarvam.used
    assert "secret-key" not in r.text and c.get("/api/me").json()["calls"] is True


@pytest.mark.parametrize("missing", READY)
def test_calls_are_off_until_everything_is_set(missing):
    c, sarvam, url = opened(**{**READY, missing: ""})
    assert c.get("/api/me").json()["calls"] is False
    assert c.get(f"{url}/{ADDRESS}").json()["error"]["code"] == "no_calls" and ("call",) not in sarvam.used


def test_calls_have_a_daily_limit():
    c, sarvam, url = opened(**READY, calls_per_day=1)
    assert c.get(f"{url}/{ADDRESS}").status_code == 200
    r = c.get(f"{url}/{ADDRESS}")
    assert r.status_code == 429 and "type your question" in r.json()["error"]["message"] and sarvam.used.count(("call",)) == 1


def test_the_tutor_gets_the_notes_with_their_pages():
    c, _, url = opened(PAGE_1, "Overfitting\nThe model remembers noise.")
    notes = c.post(url, json={}).json()["notes"]
    assert notes.startswith("Page 1:") and "Page 2:" in notes and "remembers noise" in notes


def test_long_notes_are_cut_to_the_parts_about_the_question():
    pages = [f"Chapter {i}\n" + f"filler{i} words " * 140 for i in range(30)]
    pages[22] = "Dropout\nDropout switches off random units. " + "It helps a network generalise. " * 20
    c, _, url = opened(*pages)
    about = c.post(url, json={"about": "what is dropout"}).json()["notes"]
    assert "switches off random units" in about and len(about) <= CALL_CHARS
    whole = c.post(url, json={}).json()["notes"]
    assert len(whole) <= CALL_CHARS and int(whole.rsplit("Page ", 1)[1].split(":")[0]) > 15  # not only the start


def test_the_key_goes_to_sarvam_in_a_header():
    def answer(request):
        assert request.headers["x-api-key"] == "secret-key" and "secret-key" not in str(request.url)
        assert request.url.path == "/api/app-runtime/orgs/org/workspaces/space/apps/agent/url"
        return httpx.Response(200, json={"url": "wss://x", "reference_id": "r", "more": 1})
    assert client(answer).call_address() == {"url": "wss://x", "reference_id": "r"}


def test_an_agent_without_a_version_is_reported():
    with pytest.raises(AppError) as e:
        client(lambda r: httpx.Response(200, json={"url": None})).call_address()
    assert e.value.code == "no_tutor"


def test_a_refusal_by_sarvam_is_reported():
    with pytest.raises(AppError) as e:
        client(lambda r: httpx.Response(402, text="no credits")).call_address()
    assert e.value.code == "no_credits"
