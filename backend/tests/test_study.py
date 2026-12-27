"""Grading, follow-up, doubts, quiz, scans, translation and the progress report."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.pdf import extract_pages
from app.quiz import write_quiz
from app.sarvam import SarvamClient, ScanBlock
from app.search import FINAL_K, Notes
from app.tutor import _candidates, answer_doubt
from tests.fakes import GOOD, GOOD_ANSWER, GOOD_MCQ, PAGE_1, FakeSarvam, make_pdf, make_scan


def notes():
    return extract_pages(make_pdf(PAGE_1), 10)


def start(sarvam, data=None):
    c = TestClient(create_app(Settings(), sarvam))
    doc = c.post("/api/documents", files={"file": ("n.pdf", data or make_pdf(PAGE_1), "application/pdf")}).json()
    return c, f"/api/documents/{doc['id']}", doc


def answered(sarvam):
    c, url, _ = start(sarvam)
    q = f"{url}/questions/{c.post(f'{url}/questions', json={}).json()['id']}"
    assert c.post(f"{q}/grade").json()["error"]["code"] == "not_answered"
    c.post(f"{q}/answer", files={"audio": ("a", b"x", "audio/webm")})
    return c, url, q


# --- Viva: support check, grading, follow-up ---

def test_unsupported_points_are_dropped_or_retried():
    three = {**GOOD, "points": [*GOOD["points"], {"point": "Adam fixes this", "passage": 2}]}
    sarvam = FakeSarvam(three, yes=lambda t: 0.1 if "Adam" in t else 0.9)
    c, url, _ = start(sarvam)
    q = c.post(f"{url}/questions", json={}).json()
    points = c.get(f"{url}/questions/{q['id']}/source").json()["points"]
    assert len(points) == 2 and len(sarvam.calls) == 1
    c, url, _ = start(FakeSarvam(yes=lambda t: 0.1))
    assert c.post(f"{url}/questions", json={}).json()["error"]["code"] == "no_question"


@pytest.mark.parametrize("pick,score,word", [
    (lambda t: "covered", 1.0, "Well done"),
    (lambda t: "covered" if "overshoot the minimum (" in t else "missed", 0.5, "You missed this: The loss can diverge."),
    (lambda t: "partial", 0.5, "You were close"),
    (lambda t: None, None, "could not judge"),
])
def test_grade(pick, score, word):
    c, url, q = answered(FakeSarvam(pick=pick))
    g = c.post(f"{q}/grade").json()
    assert g["score"] == score and word in g["feedback"] and g["page"] == 1 and all(p["quote"] for p in g["points"])
    assert len(c.get(f"{url}/report").json()) == (score is not None)
    assert c.get(f"{q}/feedback/speech").content == b"mp3"


def test_a_new_answer_is_graded_again():
    sarvam = FakeSarvam(pick=lambda t: "missed")
    c, _, q = answered(sarvam)
    assert c.post(f"{q}/grade").json()["score"] == 0
    c.get(f"{q}/feedback/speech")
    sarvam.pick = lambda t: "covered"
    c.post(f"{q}/answer", files={"audio": ("a", b"y", "audio/webm")})
    assert c.post(f"{q}/grade").json()["score"] == 1
    c.get(f"{q}/feedback/speech")
    assert [u[1][:4] for u in sarvam.used if u[0] == "speak"] == ["You ", "Well"]


def test_follow_up_targets_the_missed_point_and_is_new():
    other = {**GOOD, "question": "How would you notice that the loss is getting worse?"}
    sarvam = FakeSarvam(GOOD, GOOD, other, pick=lambda t: "missed" if "Point: The loss can" in t else "covered")
    c, _, q = answered(sarvam)
    assert c.post(f"{q}/follow-up").json()["error"]["code"] == "not_graded"
    c.post(f"{q}/grade")
    f = c.post(f"{q}/follow-up").json()
    assert f["question"] == other["question"] and f["follow_up"] and len(sarvam.calls) == 3
    assert "- The loss can diverge" in sarvam.calls[1][1]["content"]


def test_follow_up_asks_only_for_what_was_left_out():
    first = {**GOOD, "points": [{**GOOD["points"][0], "passage": 1}, GOOD["points"][1]]}
    stop = {**first, "question": "What can the loss do when each step is too long?"}
    away = {**GOOD, "question": "Which number sets the size of a step?", "points": first["points"][:1]}
    sarvam = FakeSarvam(first, first, away, stop, pick=lambda t: "missed" if "Point: The loss can" in t else "covered")
    c, _, q = answered(sarvam)
    c.post(f"{q}/grade")
    f = c.post(f"{q}/follow-up").json()
    said = [call[-1]["content"] for call in sarvam.calls[2:]]
    assert "another passage" not in said[0] and all("The loss can diverge" in t for t in said)
    assert f["question"] == stop["question"]
    points = c.get(f"{q.rsplit('/', 1)[0]}/{f['id']}/source").json()["points"]
    assert [p["point"] for p in points] == [GOOD["points"][1]["point"]]


def test_an_idea_said_twice_is_one_point():
    c, url, _ = start(FakeSarvam(again=lambda text, state: 0.8))
    q = c.post(f"{url}/questions", json={}).json()
    points = c.get(f"{url}/questions/{q['id']}/source").json()["points"]
    assert [p["point"] for p in points] == ["Updates overshoot the minimum"]


def test_a_follow_up_is_not_the_first_question_in_other_words():
    reworded = {**GOOD, "question": "For what reason does training break down if steps are huge?"}
    other = {**GOOD, "question": "What would you see in the loss after one step that is too long?"}
    sarvam = FakeSarvam(GOOD, GOOD, reworded, other, pick=lambda t: "missed",
                        again=lambda text, state: 0.8 if "first_question" in text and state["question"] == reworded["question"] else 0.1)
    c, _, q = answered(sarvam)
    c.post(f"{q}/grade")
    assert c.post(f"{q}/follow-up").json()["question"] == other["question"]
    assert "first question again in other words" in sarvam.calls[-1][-1]["content"]


def test_a_follow_up_close_to_the_first_question_is_better_than_none():
    near = {**GOOD, "question": "For what reason does training break down if steps are huge?"}
    sarvam = FakeSarvam(GOOD, GOOD, near, pick=lambda t: "missed", again=lambda text, state: 0.8 if "first_question" in text else 0.1)
    c, _, q = answered(sarvam)
    c.post(f"{q}/grade")
    assert c.post(f"{q}/follow-up").json()["question"] == near["question"]


def test_practise_one_page():
    c, url, _ = start(FakeSarvam(), make_pdf(PAGE_1, PAGE_1, PAGE_1))
    assert c.post(f"{url}/questions", json={"pages": [3]}).json()["page"] == 3


def test_a_viva_stays_on_the_pages_of_the_day():
    for day in ([2, 5], [5, 2]):   # the plan puts pages without an answer first
        c, url, _ = start(FakeSarvam(), make_pdf(*[PAGE_1] * 6))
        assert c.post(f"{url}/questions", json={"pages": day}).json()["page"] == day[0]


def test_a_study_plan_leaves_out_pages_with_nothing_to_learn():
    sarvam = FakeSarvam()
    c, url, _ = start(sarvam, make_pdf("Thank you", PAGE_1, PAGE_1))
    rows = c.get(f"{url}/study-pages").json()
    assert [r["page"] for r in rows] == [2, 3] and all(isinstance(r["title"], str) for r in rows)
    assert not sarvam.calls   # a plan costs nothing


# --- Doubts ---

def ask(sarvam, question="Why does a large learning rate fail?", pages=None, **kw):
    return answer_doubt(sarvam, Notes(sarvam, pages or notes()), question, "en", [], **kw)


def test_answer_cites_passages_and_drops_unsupported_statements():
    d = ask(FakeSarvam(GOOD_ANSWER))
    assert d.found and not d.partly and [s.page for s in d.statements] == [1, 1] and "overshoot" in d.statements[0].quote
    assert len(ask(FakeSarvam(GOOD_ANSWER, yes=lambda t: 0.1 if "remedy" in t else 0.9)).statements) == 1


def test_answer_that_is_never_supported_is_an_error():
    sarvam = FakeSarvam(GOOD_ANSWER, yes=lambda t: 0.1)
    with pytest.raises(AppError) as e:
        ask(sarvam)
    assert e.value.code == "no_answer" and len(sarvam.calls) == 3


def test_wrong_passage_number_is_corrected_without_another_try():
    wrong = {"topic": "Rate", "statements": [{"text": "The updates overshoot the minimum and the loss can diverge, as stated in passage 1.", "passage": 40}]}
    sarvam = FakeSarvam(wrong)
    [s] = ask(sarvam).statements
    assert len(sarvam.calls) == 1 and "too large" in s.quote and s.text.endswith("can diverge.")


def test_the_named_passage_goes_first_unless_another_is_a_near_copy():
    from app.llm import number
    cited, _ = number(notes(), 10_000)
    assert _candidates("Training slows down badly", 4, cited)[0] == 4
    assert _candidates("If the learning rate is too small, training becomes slow", 4, cited) == [3, 4]


def test_saying_the_notes_do_not_answer_is_not_an_answer():
    refusal = {"topic": "Axis", "statements": [{"text": "The notes do not state what the axis shows.", "passage": 1}]}
    sarvam = FakeSarvam(refusal, GOOD_ANSWER)
    assert len(ask(sarvam).statements) == 2 and "Always answer" in sarvam.calls[1][-1]["content"]


def test_modes_change_the_instructions():
    for mode, words in (("brief", "1 to 3"), ("detailed", "4 to 8")):
        sarvam = FakeSarvam(GOOD_ANSWER)
        assert ask(sarvam, mode=mode).mode == mode and words in sarvam.calls[0][1]["content"]


# --- Search ---

FILLER = "Photosynthesis happens in green leaves and needs light."


def long_notes(*extra):
    return extract_pages(make_pdf(*[f"{FILLER} Leaf {i}." for i in range(20)], *extra), 60)


def test_long_notes_keep_the_relevant_page():
    sarvam = FakeSarvam(GOOD_ANSWER)
    d = ask(sarvam, "What does a large learning rate do?", long_notes(PAGE_1))
    sent = sarvam.calls[0][1]["content"]
    assert "overshoot the minimum" in sent and sent.count("Photosynthesis") == FINAL_K - 1 and d.found


def test_search_by_meaning_crosses_languages_and_keywords_are_the_fallback():
    hindi = "सीखने की गति ज़्यादा हो तो?"  # shares no word with the page
    assert 21 in [p.number for p in Notes(FakeSarvam(), long_notes(PAGE_1)).search(hindi)]
    down = Notes(FakeSarvam(vectors=AppError(503, "sarvam_down", "x")), long_notes(PAGE_1))
    assert not down.ready() and 21 in [p.number for p in down.search("learning rate")] and not down.search(hindi)


def test_a_part_whose_heading_is_named_is_kept():
    crowd = [f"The word entropy, entropy and entropy again, in remark {i}." for i in range(12)]
    pdf = long_notes(*crowd, "3. Entropy\n\nIt measures how mixed a set of labels is.")
    assert 33 in [p.number for p in Notes(FakeSarvam(vectors=()), pdf).search("Define entropy.")]


def test_short_notes_are_not_embedded():
    sarvam = FakeSarvam(GOOD_ANSWER)
    ask(sarvam)
    assert not [u for u in sarvam.used if u[0] == "embed"]


# --- Doubts over HTTP ---

def test_doubt_translation_and_speech_are_cached():
    sarvam = FakeSarvam(GOOD_ANSWER)
    c, url, _ = start(sarvam)
    d = c.post(f"{url}/doubts", json={"question": "Why does it fail?"}).json()
    at = f"{url}/doubts/{d['id']}"
    for _ in range(2):
        assert c.get(f"{at}/text", params={"language": "ta-IN"}).json()["texts"][0].startswith("ta-IN: The updates")
        assert c.get(f"{at}/speech", params={"language": "ta-IN"}).content == b"mp3"
    assert [u[0] for u in sarvam.used] == ["translate", "speak"] and sarvam.used[1][2] == "ta-IN"
    assert c.get(f"{at}/text", params={"language": "en-IN"}).json()["texts"] == [s["text"] for s in d["statements"]]
    assert c.get(f"{at}/text", params={"language": "fr-FR"}).status_code == 422


def test_spoken_doubt_is_dictated_with_the_words_of_the_notes():
    sarvam = FakeSarvam(heard="entropy क्या है?")
    c, url, _ = start(sarvam)
    r = c.post(f"{url}/dictate", files={"audio": ("a", b"x", "audio/webm;codecs=opus")})
    assert r.json()["transcript"] == "entropy क्या है?"
    [(what, kind, reference)] = sarvam.used
    assert (what, kind) == ("dictate", "audio/webm") and "learning rate" in reference


@pytest.mark.parametrize("status,code,used", [(503, "sarvam_down", ["transcribe"]), (429, "rate_limited", ["transcribe"]), (402, "no_credits", []), (422, "bad_audio", [])])
def test_a_spoken_doubt_falls_back_to_the_plain_words(status, code, used):
    sarvam = FakeSarvam(heard="what is entropy")
    def down(*_):
        raise AppError(status, code, "x")
    sarvam.dictate = down
    c, url, _ = start(sarvam)
    r = c.post(f"{url}/dictate", files={"audio": ("a", b"x", "audio/webm")})
    assert [u[0] for u in sarvam.used] == used and (r.json().get("transcript") == "what is entropy") == bool(used)


def test_an_answer_that_is_marked_keeps_the_exact_words():
    sarvam = FakeSarvam()
    c, url, _ = start(sarvam)
    c.post(f"{url}/transcribe", files={"audio": ("a", b"x", "audio/webm")})
    assert [u[0] for u in sarvam.used] == ["transcribe"]


# --- Quiz ---

def test_quiz_hides_the_answer_and_counts_the_first_try():
    c, url, _ = start(FakeSarvam(GOOD_MCQ))
    [q] = c.post(f"{url}/quiz", json={}).json()
    assert set(q) == {"id", "topic", "question", "options", "language"}
    right = q["options"].index(GOOD_MCQ["correct"])
    first = c.post(f"{url}/quiz/{q['id']}/answer", json={"choice": right}).json()
    assert first["answer"] == right and "overshoot" in first["quote"]
    assert c.post(f"{url}/quiz/{q['id']}/answer", json={"choice": (right + 1) % 4}).json()["choice"] == right
    assert c.get(f"{url}/report").json() == [{"page": 1, "topic": "Learning rate", "answers": 1, "score": 1.0}]


@pytest.mark.parametrize("first", [
    {**GOOD_MCQ, "wrong": ["Same", "same", "Other"]}, {**GOOD_MCQ, "correct": "(A) The loss"},
    {**GOOD_MCQ, "question": "Which?\n(A) x"}, {**GOOD_MCQ, "passage": 50}, {**GOOD_MCQ, "correct": "Prism picks another option"},
])
def test_bad_quiz_question_is_rewritten(first):
    sarvam = FakeSarvam(first, GOOD_MCQ)
    [q] = write_quiz(sarvam, notes(), "en", [])
    assert q.options[q.answer] == GOOD_MCQ["correct"]


def test_quiz_that_prism_disagrees_with_is_refused():
    with pytest.raises(AppError) as e:
        write_quiz(FakeSarvam(GOOD_MCQ, pick=lambda t: None), notes(), "en", [])
    assert e.value.code == "no_question"


# --- Scans ---

def test_scan_reads_only_scanned_pages_once():
    sarvam = FakeSarvam(blocks=[ScanBlock(1, PAGE_1, (0.1, 0.2, 0.9, 0.5))])
    c, url, doc = start(sarvam, make_scan(PAGE_1, "", PAGE_1))
    assert (doc["pages_with_text"], doc["scanned_pages"]) == (2, 1)
    for _ in range(2):
        assert c.post(f"{url}/scan", json={"language": "hi"}).json()["pages_with_text"] == 3
    assert sarvam.used == [("read_scan", 1, "hi-IN")]
    q = c.post(f"{url}/questions", json={"pages": [2]}).json()
    [box] = c.get(f"{url}/questions/{q['id']}/source").json()["points"][0]["boxes"]
    assert box == pytest.approx([59.5, 168.4, 535.5, 421], abs=0.5)


def test_unreadable_scan():
    c, url, _ = start(FakeSarvam(), make_scan(""))
    assert c.post(f"{url}/scan", json={}).json()["error"]["code"] == "no_text"


# --- Sarvam wrapper ---

def real(**parts):
    client = SarvamClient(Settings(api_key="test-key"))
    client._client = SimpleNamespace(**parts)
    return client


def test_prism_requests():
    seen = []

    def create(**kw):
        seen.append(kw)
        return SimpleNamespace(answers={"a": SimpleNamespace(noul=0.7, probabilities={"x": 0.6, "y": 0.4})})
    s = real(decisions=SimpleNamespace(create=create))
    assert s.probability("state", {"a": "Is it?"}) == {"a": 0.7}
    assert s.choose("state", {"a": ("Which?", {"x": "X", "y": "Y"})}) == {"a": {"x": 0.6, "y": 0.4}}
    assert seen[0]["model"] == "sarvam-prism" and [k["questions"]["a"]["type"] for k in seen] == ["noul", "choice"]
    with pytest.raises(AppError):
        s.probability("state", {"missing": "Is it?"})


def test_document_ai_skips_picture_descriptions():
    def block(tag, text):
        return SimpleNamespace(layout_tag=tag, text=text, bbox_norm=[0, 0, 1, 1])
    page = SimpleNamespace(page_num=1, blocks=[block("paragraph", "Real text"), block("image", "A graph that shows")])
    s = real(doc_ai=SimpleNamespace(
        parse=lambda **kw: SimpleNamespace(job_id="j"), get_status=lambda job_id: SimpleNamespace(status="completed"),
        get_results=lambda job_id: SimpleNamespace(documents=[SimpleNamespace(pages=[page])])))
    assert [b.text for b in s.read_scan(b"", "en-IN")] == ["Real text"]


def test_translate_request():
    seen = {}
    s = real(text=SimpleNamespace(translate=lambda **kw: seen.update(kw) or SimpleNamespace(translated_text="ok")))
    assert s.translate("x", "en-IN", "ta-IN") == "ok" and seen["model"] == "mayura:v1"


def test_quiz_options_do_not_mention_the_passage():
    """Seen live as a wrong option: "To remove all weights from the passage"."""
    slip = {**GOOD_MCQ, "wrong": ["Weights are removed from the passage", *GOOD_MCQ["wrong"][1:]]}
    s = FakeSarvam(slip, GOOD_MCQ)
    assert write_quiz(s, notes(), "en", [])[0].question == GOOD_MCQ["question"] and len(s.calls) == 2
