"""The MCP connector, over HTTP as an agent calls it."""

import json

import pytest
from fastapi.testclient import TestClient

from app import connector
from app.config import Settings
from app.main import create_app
from app.web import WebNotes
from app.pdf import extract_pages
from tests.fakes import GOOD, GOOD_ANSWER, PAGE_1, FakeSarvam, make_pdf, make_scan

TEXT = f"{PAGE_1}\n\nMomentum keeps a running average of past gradients.\n\n{PAGE_1}"


class Agent:
    def __init__(self, client: TestClient) -> None:
        self.client = client

    def ask(self, method: str, **params) -> dict:
        r = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                             headers={"Accept": "application/json, text/event-stream"})
        assert r.status_code == 200, r.text
        return r.json()["result"]

    def use(self, name: str, **arguments) -> dict:
        result = self.ask("tools/call", name=name, arguments=arguments)
        assert not result.get("isError"), result
        return json.loads(result["content"][0]["text"])

    def fails(self, name: str, **arguments) -> str:
        result = self.ask("tools/call", name=name, arguments=arguments)
        assert result["isError"], result
        return result["content"][0]["text"]


@pytest.fixture
def agent_for():
    opened = []

    def make(*replies, settings=None, **fake) -> Agent:
        sarvam = FakeSarvam(*replies, **fake)
        client = TestClient(create_app(settings or Settings(), sarvam))
        client.__enter__()
        opened.append(client)
        agent = Agent(client)
        agent.sarvam = sarvam
        return agent
    yield make
    for c in opened:
        c.__exit__(None, None, None)


def test_an_agent_can_connect_and_see_the_tools(agent_for):
    a = agent_for()
    hello = a.ask("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "test", "version": "1"})
    assert hello["serverInfo"]["name"] == "Sarvam Tutor" and "Never answer for the student" in hello["instructions"]
    tools = {t["name"]: t for t in a.ask("tools/list")["tools"]}
    assert set(tools) == {"open_notes", "ask_notes", "ask_viva_question", "mark_viva_answer", "write_revision_notes", "show_weak_topics"}
    assert all(t["description"] for t in tools.values())
    assert "ta" in json.dumps(tools["ask_notes"]["inputSchema"])


def test_a_public_host_name_is_accepted(agent_for):
    r = agent_for().client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                headers={"Accept": "application/json, text/event-stream", "Host": "tutor.example"})
    assert r.status_code == 200


def test_text_becomes_notes_with_pages(agent_for):
    a = agent_for(GOOD_ANSWER)
    notes = a.use("open_notes", text=TEXT, title="Optimisers")
    assert notes["name"] == "Optimisers" and notes["pages"] == 1
    answer = a.use("ask_notes", notes_id=notes["notes_id"], question="What if the learning rate is too large?")
    assert answer["in_notes"] and {s["source"] for s in answer["answer"]} == {"Page 1"}
    assert "too short" in a.fails("open_notes", text="Only a few words.")
    assert "not both" in a.fails("open_notes", text=TEXT, link="example.com")


def test_a_link_becomes_notes(agent_for, monkeypatch):
    data = make_pdf(PAGE_1, PAGE_1)
    monkeypatch.setattr(connector, "read_link", lambda url, *_: WebNotes("Paper", url, data, extract_pages(data, 10), "Only the text."))
    assert agent_for().use("open_notes", link="https://example.com/p.pdf") | {"notes_id": ""} == {
        "notes_id": "", "name": "Paper", "pages": 2, "pages_with_text": 2, "note": "Only the text."}


def test_scanned_notes_are_sent_to_the_website(agent_for, monkeypatch):
    data = make_scan("")
    monkeypatch.setattr(connector, "read_link", lambda url, *_: WebNotes("Scan", url, data, extract_pages(data, 10)))
    assert "website" in agent_for().fails("open_notes", link="https://example.com/scan.pdf")


def test_sample_notes_open_without_anything(agent_for):
    assert agent_for().use("open_notes")["name"] == "Sample notes"


def test_viva_keeps_the_expected_points_until_the_answer(agent_for):
    a = agent_for(GOOD, pick=lambda text: "covered" if "overshoot" in text.split("(The notes say")[0] else "missed")
    notes = a.use("open_notes", text=TEXT)["notes_id"]
    q = a.use("ask_viva_question", notes_id=notes)
    assert set(q) == {"question_id", "topic", "question"} and "overshoot" not in json.dumps(q)
    marked = a.use("mark_viva_answer", notes_id=notes, question_id=q["question_id"], answer="It jumps over the minimum.")
    assert marked["score_percent"] == 50 and marked["page"] == 1
    assert [p["result"] for p in marked["points"]] == ["covered", "missed"]
    assert a.use("show_weak_topics", notes_id=notes)["topics"] == [{"topic": "Learning rate", "page": 1, "answers": 1, "score_percent": 50}]


def test_revision_notes_have_pages(agent_for):
    a = agent_for({"title": "Learning rate", "points": [{"text": "A large learning rate can make the loss diverge.", "passage": 2}]})
    notes = a.use("open_notes", text=TEXT)["notes_id"]
    assert a.use("write_revision_notes", notes_id=notes)["sections"][0]["points"][0]["page"] == 1
    assert "between 1 and 1" in a.fails("write_revision_notes", notes_id=notes, first_page=9)


def test_mistakes_come_back_as_messages_the_agent_can_act_on(agent_for):
    a = agent_for()
    assert "Add them again" in a.fails("ask_notes", notes_id="0" * 32, question="What is this?")
    notes = a.use("open_notes", text=TEXT)["notes_id"]
    assert "Start a new one" in a.fails("mark_viva_answer", notes_id=notes, question_id="nope", answer="x")
    assert "pages 1 to 1" in a.fails("ask_viva_question", notes_id=notes, page=7)
    assert "language" in a.fails("ask_notes", notes_id=notes, question="What is this?", language="fr")


def test_a_crash_does_not_tell_the_agent_what_broke(agent_for):
    a = agent_for(RuntimeError("secret detail"))
    notes = a.use("open_notes", text=TEXT)["notes_id"]
    assert "secret" not in a.fails("ask_viva_question", notes_id=notes)


def test_agents_and_the_website_share_the_daily_limit(agent_for):
    a = agent_for(settings=Settings(requests_per_day=6))
    notes = a.use("open_notes", text=TEXT)["notes_id"]
    q = a.use("ask_viva_question", notes_id=notes)["question_id"]
    assert "limit for today" in a.fails("write_revision_notes", notes_id=notes)  # 5 more would make 7
    assert a.client.get(f"/api/documents/{notes}/session").status_code == 404  # the website cannot open an agent's notes
    site = a.client.post("/api/documents", files={"file": ("n.pdf", make_pdf(PAGE_1), "application/pdf")}).json()["id"]
    for _ in range(3):
        assert a.client.get(f"/api/documents/{site}/questions/none/speech").status_code == 404  # it still counts
    assert "limit for today" in a.fails("mark_viva_answer", notes_id=notes, question_id=q, answer="It diverges.")
    assert a.use("show_weak_topics", notes_id=notes) == {"topics": []}  # free
