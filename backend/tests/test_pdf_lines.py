"""Sentences stay whole when a PDF stores each line as its own block."""

import pymupdf

from app.pdf import extract_pages, passages


def read(lines: list[tuple[float, float, str]]) -> list[str]:
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, text in lines:
        page.insert_text((x, y), text, fontsize=11)
    return [p.text for p in passages(extract_pages(doc.tobytes(), 5)[0])]


FIRST = "Power is sent over long distances at high voltage. For the same power, a higher voltage needs a"


def test_a_sentence_split_over_two_lines_is_one_passage():
    assert read([(60, 100, FIRST), (60, 120, "smaller current, so less energy is lost as heat in the cables.")]) == [
        "Power is sent over long distances at high voltage.",
        "For the same power, a higher voltage needs a smaller current, so less energy is lost as heat in the cables."]


def test_the_box_covers_both_lines():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 100), FIRST, fontsize=11)
    page.insert_text((60, 120), "smaller current.", fontsize=11)
    box = extract_pages(doc.tobytes(), 5)[0].blocks[0].bbox
    assert box[1] < 95 and box[3] > 118


def test_headings_and_lists_stay_apart():
    long = "Implement gradient descent with backtracking and compare the results you get on each data set"
    assert read([(60, 100, "Input format"), (60, 120, "The first line contains the number of test cases and it is followed by each case.")])[0] == "Input format"
    assert len(read([(60, 100, long), (60, 120, "(b) Comment on the type of critical points")])) == 2
    assert len(read([(60, 100, long), (60, 120, "- Compare all of these methods")])) == 2
    assert len(read([(60, 100, "Supervised learning"), (60, 120, "Unsupervised learning")])) == 2


def test_a_new_paragraph_stays_apart():
    assert len(read([(60, 100, FIRST), (60, 150, "Household appliances are connected in parallel")])) == 3
