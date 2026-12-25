"""Chats are kept by the browser. The server uses what it sends, and takes back what a restart lost."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.sarvam import ScanBlock
from tests.fakes import GOOD_ANSWER, PAGE_1, FakeSarvam, make_pdf, make_scan

ID = "a" * 32


def client(sarvam, data):
    c = TestClient(create_app(Settings(), sarvam))
    return c, "/api/documents/" + c.post("/api/documents", files={"file": ("n.pdf", data, "application/pdf")}).json()["id"]


def test_the_chat_that_is_sent_is_the_one_that_counts():
    sarvam = FakeSarvam(GOOD_ANSWER)
    c, url = client(sarvam, make_pdf(PAGE_1))
    c.post(f"{url}/doubts", json={"question": "An older chat about slopes?"})
    c.post(f"{url}/doubts", json={"question": "But why?", "earlier": [{"question": "What is divergence?", "answer": "It grows."}]})
    sent = sarvam.calls[-1][1]["content"]
    assert "What is divergence?" in sent and "It grows." in sent and "slopes" not in sent
    c.post(f"{url}/doubts", json={"question": "Start again?", "earlier": []})
    assert "<earlier>" not in sarvam.calls[-1][1]["content"]


def test_a_very_long_chat_is_refused_and_a_good_one_is_not():
    c, url = client(FakeSarvam(GOOD_ANSWER), make_pdf(PAGE_1))
    said = {"question": "Why?", "answer": "x" * 2000}
    assert c.post(f"{url}/doubts", json={"question": "And now?", "earlier": [said] * 8}).status_code == 201
    assert c.post(f"{url}/doubts", json={"question": "And now?", "earlier": [said] * 9}).status_code == 422


def test_an_answer_from_an_old_chat_can_be_heard_and_translated_again():
    sarvam = FakeSarvam(GOOD_ANSWER)
    c, url = client(sarvam, make_pdf(PAGE_1))
    d = c.post(f"{url}/doubts", json={"question": "Why does it fail?"}).json()
    answer = {k: v for k, v in d.items() if k != "id"}
    c2, url2 = client(sarvam, make_pdf(PAGE_1))  # a restarted server
    assert c2.get(f"{url2}/doubts/{ID}/speech?language=en-IN").json()["error"]["code"] == "not_found"
    assert c2.put(f"{url2}/doubts/{ID}", json=answer).status_code == 204
    assert c2.get(f"{url2}/doubts/{ID}/speech?language=en-IN").content == b"mp3"
    assert c2.get(f"{url2}/doubts/{ID}/text?language=ta-IN").json()["texts"][0].startswith("ta-IN")
    assert c2.put(f"{url2}/doubts/nope", json=answer).status_code == 422
    too_long = {**answer, "statements": answer["statements"] * 20}
    assert c2.put(f"{url2}/doubts/{'b' * 32}", json=too_long).status_code == 422


def test_text_read_from_a_scan_comes_back_without_paying_again():
    sarvam = FakeSarvam(GOOD_ANSWER, blocks=[ScanBlock(1, PAGE_1, (0.1, 0.2, 0.9, 0.5))])
    c, url = client(sarvam, make_scan(""))
    assert c.get(f"{url}/read").json() == {"pages": []}
    c.post(f"{url}/scan", json={})
    read = c.get(f"{url}/read").json()
    assert PAGE_1[:30] in read["pages"][0]["blocks"][0]["text"]
    c2, url2 = client(sarvam, make_scan(""))
    back = c2.post(f"{url2}/read", json=read).json()
    assert back["scanned_pages"] == 0 and back["pages_with_text"] == 1
    assert sum(u[0] == "read_scan" for u in sarvam.used) == 1
    assert c2.post(f"{url2}/doubts", json={"question": "Why does it fail?"}).json()["statements"][0]["boxes"]


def test_typed_pages_cannot_be_overwritten():
    c, url = client(FakeSarvam(GOOD_ANSWER), make_pdf(PAGE_1))
    c.post(f"{url}/read", json={"pages": [{"number": 1, "blocks": [{"text": "Something else.", "bbox": [0, 0, 1, 1]}]}]})
    assert c.get(f"{url}/read").json() == {"pages": []}
