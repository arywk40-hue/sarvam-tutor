"""The highlight shows the sentence that a point comes from, not its whole paragraph."""

import pymupdf

from app.pdf import extract_pages, lines_of, passages

FIRST = "Gradient descent moves the weights against the gradient."
SECOND = "A learning rate that is too large can overshoot the minimum, and then the loss grows with every step instead of going down."
THIRD = "A small one is slow."


def page_of(text):
    with pymupdf.open() as doc:
        doc.new_page().insert_textbox((72, 72, 380, 400), text, fontsize=12)
        return doc.tobytes()


def test_each_sentence_of_a_paragraph_has_its_own_lines():
    data = page_of(f"{FIRST} {SECOND} {THIRD}")
    found = passages(extract_pages(data, 5)[0])
    assert [p.text for p in found] == [FIRST, SECOND, THIRD]
    boxes = [lines_of(data, 1, p.bbox, p.text) for p in found]
    assert [len(b) for b in boxes][1] >= 2  # it runs over several lines
    x0, y0, x1, y1 = found[0].bbox
    for box in sum(boxes, []):
        assert x0 - 1 <= box[0] < box[2] <= x1 + 1 and y0 - 1 <= box[1] < box[3] <= y1 + 1
    assert boxes[0][0][1] < boxes[2][0][1] and boxes[2][-1] not in boxes[0]
    with pymupdf.open(stream=data) as doc:
        assert "small one is slow" in " ".join(doc[0].get_text(clip=pymupdf.Rect(boxes[2][-1])).split())


def test_a_word_cut_at_the_end_of_a_line_is_found():
    data = page_of("The loss can over-\nshoot the minimum. Then it grows.")
    first = passages(extract_pages(data, 5)[0])[0]
    assert "overshoot" in first.text and len(lines_of(data, 1, first.bbox, first.text)) == 2


def test_the_whole_block_is_shown_when_the_sentence_is_not_there():
    data = page_of(FIRST)
    block = extract_pages(data, 5)[0].blocks[0].bbox
    assert lines_of(data, 1, block, "Something else.") == [block] and lines_of(data, 1, block, " ") == [block]


def test_letters_that_the_font_joins_are_found():
    data = page_of(f"The first fixation differs. {THIRD}")
    block = extract_pages(data, 5)[0].blocks[0].bbox
    whole = lines_of(data, 1, block, "The first fixation differs.")
    assert lines_of(data, 1, block, "The \ufb01rst \ufb01xation di\ufb00ers.") == whole != [block]
