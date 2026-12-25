"""A link -> notes. A paper becomes its own PDF. An article becomes clean pages with the site's own text.

The server opens addresses that visitors type, so every hop is checked: only http(s) on the normal ports, only public
addresses, and the connection goes to the exact address that was checked.
"""

import html
import io
import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from urllib.parse import unquote

import httpx
import pymupdf
import trafilatura
from lxml import etree

from app.errors import AppError
from app.pdf import Block, Page, extract_pages, one_at_a_time

SECONDS = 25
HOPS = 6
MAX_HTML = 5 * 1024 * 1024
MAX_TEXT = 400_000
MIN_WORDS = 80
BLOCK_CHARS = 1500  # longer paragraphs are cut at a sentence, so that a block always fits on one page
AGENT = "Mozilla/5.0 (compatible; StudyTool/1.0)"
NAT64 = ipaddress.ip_network("64:ff9b::/96")
MARGIN, PAGE = 56, pymupdf.paper_rect("a4")
CSS = "* {font-family: sans-serif; margin: 0} p {font-size: 11pt; line-height: 1.5} h1 {font-size: 19pt} h2 {font-size: 14pt}"


@dataclass(frozen=True)
class WebNotes:
    name: str
    url: str
    data: bytes
    pages: list[Page]
    note: str = ""


def bad_link(message: str) -> AppError:
    return AppError(422, "bad_link", message)


class Refused(AppError):
    """The website answered with an error."""

    def __init__(self, code_seen: int) -> None:
        super().__init__(422, "bad_link", f"The website refused to open this page (code {code_seen}). "
                         "If you can open it yourself, save it as a PDF and upload that.")
        self.code_seen = code_seen


def public_address(host: str, port: int) -> str:
    """The address to connect to. Refused if the name leads to a private or internal machine."""
    try:
        found = [ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError, ValueError):
        found = []
    if not found:
        raise bad_link("That website could not be found. Check the link.")
    for a in found:
        a = getattr(a, "ipv4_mapped", None) or a
        if not a.is_global or a.is_multicast or (a.version == 6 and a in NAT64):
            raise bad_link("That link does not lead to a public website.")
    return str(found[0])


def fetch(url: str, max_bytes: int, accept: str = "*/*") -> tuple[str, str, bytes]:
    """(final address, content type, body), following redirects one checked hop at a time."""
    deadline = time.monotonic() + SECONDS
    with httpx.Client(timeout=10, trust_env=False, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip, deflate"}) as client:
        for _ in range(HOPS):
            try:
                at = httpx.URL(url)
            except (httpx.InvalidURL, ValueError, TypeError):
                raise bad_link("That does not look like a web link.") from None
            if at.scheme not in ("http", "https") or not at.host or at.port not in (None, 80, 443) or at.userinfo:
                raise bad_link("Use a normal web link that starts with https://")
            address = public_address(at.host, at.port or (443 if at.scheme == "https" else 80))
            request = client.build_request("GET", at.copy_with(host=address, fragment=None),
                                           headers={"Host": at.netloc.decode(), "Accept": accept}, extensions={"sni_hostname": at.raw_host.decode()})
            try:
                reply = client.send(request, stream=True)
                try:
                    if reply.is_redirect:
                        url = str(at.join(reply.headers["location"]))
                        continue
                    if reply.status_code != 200:
                        raise Refused(reply.status_code)
                    body = bytearray()
                    for part in reply.iter_bytes():
                        body += part
                        if len(body) > max_bytes:
                            raise AppError(413, "too_large", f"That page is larger than {max_bytes // 1024 // 1024} MB.")
                        if time.monotonic() > deadline:
                            raise bad_link("The website is too slow. Try again, or upload a PDF.")
                    return str(at), reply.headers.get("content-type", "").lower(), bytes(body)
                finally:
                    reply.close()
            except (httpx.HTTPError, httpx.InvalidURL, KeyError):
                raise bad_link("The website could not be opened. Check the link, or upload a PDF.") from None
    raise bad_link("That link keeps redirecting. Open it yourself and copy the final address.")


def _is_pdf(kind: str, body: bytes) -> bool:
    return b"%PDF-" in body[:1024] and "html" not in kind


def _tidy(text: str) -> str:
    text = re.sub(r"\[(?:\d+|[a-z]|note \d+|citation needed)\]", "", text)  # Wikipedia's reference marks
    return re.sub(r"\s+", " ", text).strip()


def split(text: str) -> list[str]:
    out = [""]
    for sentence in re.split(r"(?<=[.!?\u0964])\s+", text):
        for piece in [sentence[i:i + BLOCK_CHARS] for i in range(0, len(sentence), BLOCK_CHARS)]:
            if out[-1] and len(out[-1]) + len(piece) > BLOCK_CHARS:
                out.append("")
            out[-1] = f"{out[-1]} {piece}".strip()
    return [t for t in out if t]


def read_article(body: bytes) -> tuple[str, list[tuple[str, str]]]:
    """Title, and the main text as (tag, text) without menus and adverts."""
    found = trafilatura.extract(body, output_format="xml", include_comments=False, include_tables=False,
                                include_links=False, include_images=False)
    meta = trafilatura.extract_metadata(body)
    title = _tidy((meta and meta.title) or "")
    blocks: list[tuple[str, str]] = []
    size = 0
    if found:
        for e in etree.fromstring(found.encode(), etree.XMLParser(resolve_entities=False, no_network=True)).iter("head", "p", "item", "quote", "code"):
            if any(a.tag in ("p", "item", "quote") for a in e.iterancestors()):
                continue
            text = _tidy("".join(e.itertext()))
            size += len(text)
            if size > MAX_TEXT:
                break
            blocks += [("h2" if e.tag == "head" else "p", t) for t in split(text)]
    if title and (not blocks or blocks[0][1].casefold() != title.casefold()):
        blocks.insert(0, ("h1", title))
    return title, blocks


@one_at_a_time
def lay_out(blocks: list[tuple[str, str]]) -> tuple[bytes, list[Page]]:
    """A PDF to show, and pages with the original text. Reading Indian scripts back out of a PDF garbles them."""
    out = io.BytesIO()
    writer = pymupdf.DocumentWriter(out)
    pages: list[list[Block]] = []
    device, y = None, 0.0
    for tag, text in blocks:
        story = pymupdf.Story(f"<{tag}>{html.escape(text)}</{tag}>", user_css=CSS)
        more, box = story.place(pymupdf.Rect(MARGIN, y, PAGE.x1 - MARGIN, PAGE.y1 - MARGIN)) if device else (1, None)
        lonely = tag != "p" and device and box and box[3] > PAGE.y1 - 2 * MARGIN  # a heading at the foot of a page
        if more or lonely:
            if device:
                writer.end_page()
            device, y = writer.begin_page(PAGE), float(MARGIN)
            pages.append([])
            story = pymupdf.Story(f"<{tag}>{html.escape(text)}</{tag}>", user_css=CSS)
            _, box = story.place(pymupdf.Rect(MARGIN, y, PAGE.x1 - MARGIN, PAGE.y1 - MARGIN))
        story.draw(device)
        pages[-1].append(Block(text, (float(MARGIN), y, float(PAGE.x1 - MARGIN), float(box[3]))))
        y = box[3] + 9
    if device:
        writer.end_page()
    writer.close()
    return out.getvalue(), [Page(i, tuple(b)) for i, b in enumerate(pages, 1)]


def _pdf_name(url: str) -> str:
    return unquote(httpx.URL(url).path.rstrip("/").rsplit("/", 1)[-1]) or httpx.URL(url).host


def read_link(url: str, max_bytes: int, max_pages: int) -> WebNotes:
    url = url.strip()
    if not re.match(r"[a-z][a-z0-9+.-]*:", url, re.I):
        url = "https://" + url
    if repo := github.parse(url):
        return (github.read_file if repo.file else github.read_repo)(repo, url, max_bytes, max_pages)
    at, kind, body = fetch(url, max_bytes)
    if _is_pdf(kind, body):
        return WebNotes(_pdf_name(at), at, body, extract_pages(body, max_pages))
    if "html" not in kind or len(body) > MAX_HTML:
        raise bad_link("That link is not a web page or a PDF.")
    title, blocks = read_article(body)
    note = ""
    # Paper sites (arXiv and most journals) name the paper's PDF in this tag.
    paper = re.search(rb"<meta[^>]+citation_pdf_url[^>]*>", body[:300_000], re.I)
    link = paper and re.search(rb"content=[\"']([^\"']+)", paper[0], re.I)
    if link:
        try:
            pdf_at, pdf_kind, pdf = fetch(str(httpx.URL(at).join(html.unescape(link[1].decode("utf-8", "replace")))), max_bytes)
            if _is_pdf(pdf_kind, pdf):
                return WebNotes(re.sub(r"^\[[^\]]+\]\s*", "", title) or _pdf_name(pdf_at), at, pdf, extract_pages(pdf, max_pages))
        except (AppError, httpx.InvalidURL):
            pass
        note = "The paper's PDF could not be opened, so this uses only the text on its web page."
    if sum(len(t.split()) for _, t in blocks) < MIN_WORDS:
        raise bad_link("I could not find enough text on that page. If you can open it, save it as a PDF and upload that.")
    data, pages = lay_out(blocks)
    if len(pages) > max_pages:
        raise AppError(422, "too_many_pages", f"That page is too long. The limit is {max_pages} pages.")
    return WebNotes(title or httpx.URL(at).host, at, data, pages, note)


from app import github  # noqa: E402 - github.py builds on this module
