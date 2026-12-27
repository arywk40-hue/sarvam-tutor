"""A public GitHub repo -> notes: its README and its PDFs, joined into one PDF. Code is never read.

Two calls to GitHub's open API (60 an hour without a key) find the files. The PDFs come from its file server.
On a shared host other people use up those 60, so the repo's ordinary web page is read when the API says no.
"""

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from urllib.parse import quote, unquote, urlsplit

import pymupdf
from lxml import html as lxml_html

from app import web
from app.errors import AppError
from app.pdf import Page, extract_pages, one_at_a_time

API = "https://api.github.com/repos"
MAX_PDFS = 10
MAX_UNSIZED = 3  # PDFs read when their sizes are not known first
NAMED = 4  # files named in the note
MAX_LIST = 8 * 1024 * 1024
MIN_WORDS = 30
NOT_OWNERS = {"about", "apps", "collections", "enterprise", "events", "explore", "features", "login", "marketplace", "orgs",
              "pricing", "search", "settings", "sponsors", "topics", "trending", "users"}
GONE = "This GitHub repo is private or does not exist. Only public repos can be read."
BUSY = "GitHub is limiting requests for now. Try again in an hour, or upload the PDF."
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Repo:
    owner: str
    name: str
    ref: str = "HEAD"
    folder: str = ""
    file: str = ""

    @property
    def api(self) -> str:
        return f"{API}/{self.owner}/{self.name}"


def parse(url: str) -> Repo | None:
    """None for a link that is not a repo, a folder or a file on GitHub."""
    at = urlsplit(url)
    if (at.hostname or "") not in ("github.com", "www.github.com"):
        return None
    parts = [unquote(p) for p in at.path.split("/") if p]
    if len(parts) < 2 or parts[0].lower() in NOT_OWNERS or not all(re.fullmatch(r"[\w.-]+", p) for p in parts[:2]) or ".." in parts:
        return None
    owner, name = parts[0], parts[1].removesuffix(".git")
    if len(parts) == 2:
        return Repo(owner, name)
    if len(parts) >= 4 and parts[2] in ("tree", "blob", "raw"):
        rest = "/".join(parts[4:])
        return Repo(owner, name, parts[3], rest) if parts[2] == "tree" else Repo(owner, name, parts[3], file=rest)
    return None


def _api(url: str, limit: int, accept: str) -> bytes | None:
    """None when there is no such thing."""
    try:
        return web.fetch(url, limit, accept)[2]
    except web.Refused as e:
        if e.code_seen == 404:
            return None
        if e.code_seen in (403, 429):
            raise AppError(503, "github_busy", BUSY) from e
        raise


def read_markup(body: bytes) -> list[tuple[str, str]]:
    """Headings and text of a README that GitHub turned into HTML. Code blocks are left out."""
    if not body.strip():
        return []
    root = lxml_html.fromstring(body.decode("utf-8", "replace"))
    blocks: list[tuple[str, str]] = []
    size = 0
    for e in root.iter("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "tr"):
        if any(a.tag in ("li", "tr", "pre") for a in e.iterancestors()):
            continue
        for code in list(e.iter("pre")):
            code.drop_tree()
        text = " | ".join(c.text_content().strip() for c in e.iter("td", "th")) if e.tag == "tr" else e.text_content()
        text = re.sub(r"\s+", " ", text).strip()
        size += len(text)
        if size > web.MAX_TEXT:
            break
        tag = "h1" if e.tag == "h1" else "h2" if e.tag[0] == "h" else "p"
        if re.search(r"\w", text):
            blocks += [(tag, t) for t in web.split(text)]
    return blocks


def _pdfs(repo: Repo, listing: bytes | None, room: int) -> tuple[list[str], int]:
    """Paths of the PDFs to read, nearest to the top first, and how many there are in all."""
    if not listing:
        return [], 0
    inside = f"{repo.folder}/" if repo.folder else ""
    files = [f for f in json.loads(listing).get("tree", []) if f.get("type") == "blob" and f["path"].lower().endswith(".pdf") and f["path"].startswith(inside)]
    files.sort(key=lambda f: (f["path"].count("/"), f["path"].casefold()))
    chosen = []
    for f in files:
        if len(chosen) < MAX_PDFS and f.get("size", 0) <= room:
            chosen.append(f["path"])
            room -= f.get("size", 0)
    return chosen, len(files)


def _raw(repo: Repo, path: str) -> str:
    return f"https://github.com/{repo.owner}/{repo.name}/raw/{quote(repo.ref)}/{quote(path)}"


@one_at_a_time
def _join(parts: list[tuple[str, bytes, list[Page]]], max_pages: int) -> tuple[bytes, list[Page], list[tuple[str, str]]]:
    """One PDF, its pages, and each file that fitted with the pages it became."""
    pages: list[Page] = []
    used: list[tuple[str, str]] = []
    with pymupdf.open() as joined:
        for name, data, own in parts:
            if len(pages) + len(own) > max_pages:
                continue
            with pymupdf.open(stream=data, filetype="pdf") as part:
                joined.insert_pdf(part)
            first = len(pages) + 1
            pages += [replace(p, number=p.number + first - 1) for p in own]
            used.append((name, f"{name} (page {first})" if len(own) == 1 else f"{name} (pages {first} to {len(pages)})"))
        return (joined.tobytes(garbage=3, deflate=True) if pages else b""), pages, used


def _from_page(repo: Repo) -> tuple[bytes | None, bytes]:
    """The README and the files of this folder as the API would give them, but from the page that people see. Folders inside are not listed."""
    where = f"/tree/{quote(repo.ref)}/{quote(repo.folder)}" if repo.folder or repo.ref != "HEAD" else ""
    try:
        body = web.fetch(f"https://github.com/{repo.owner}/{repo.name}{where}", web.MAX_HTML, "text/html")[2]
    except web.Refused as e:
        if e.code_seen == 404:
            raise web.bad_link(GONE) from e
        raise AppError(503, "github_busy", BUSY) from e
    text = body.decode("utf-8", "replace")
    article = lxml_html.fromstring(text).xpath("//article[contains(@class, 'markdown-body')]") if text.strip() else []
    names = dict.fromkeys(json.loads(f'"{p}"') for p in re.findall(r'"path":"((?:[^"\\\\]|\\\\.)+)","contentType":"file"', text))
    pdfs = [n for n in names if n.lower().endswith(".pdf")]
    listing = {"tree": [{"type": "blob", "path": n} for n in pdfs[:MAX_UNSIZED]]}
    return (lxml_html.tostring(article[0]) if article else None), json.dumps(listing).encode()


def read_repo(repo: Repo, url: str, max_bytes: int, max_pages: int) -> web.WebNotes:
    title = f"{repo.owner}/{repo.name}" + (f"/{repo.folder}" if repo.folder else "")
    ref = quote(repo.ref, safe="")
    where = f"/{quote(repo.folder)}" if repo.folder else ""
    with ThreadPoolExecutor(4) as pool:
        readme = pool.submit(_api, f"{repo.api}/readme{where}?ref={ref}", web.MAX_HTML, "application/vnd.github.html")
        listing = pool.submit(_api, f"{repo.api}/git/trees/{ref}?recursive=1", MAX_LIST, "application/vnd.github+json")
        busy = False
        try:
            files = listing.result()
        except AppError as e:
            if e.code not in ("too_large", "github_busy"):
                raise
            busy = e.code == "github_busy"
            files = b"{}"  # a huge repo: use its README only
        if not busy:
            try:
                page = readme.result()
            except AppError as e:
                if e.code != "github_busy":
                    raise
                busy = True
        if busy:
            page, files = _from_page(repo)
        if files is None and page is None:
            raise web.bad_link(GONE)
        paths, total = _pdfs(repo, files, max_bytes)

        def load(path: str) -> bytes:
            try:
                return web.fetch(_raw(repo, path), max_bytes)[2]
            except AppError as e:
                log.info("a PDF in a repo was not downloaded: %s", e.code)
                return b""
        loaded = list(pool.map(load, paths))

    blocks = read_markup(page or b"")
    parts: list[tuple[str, bytes, list[Page]]] = []
    if sum(len(t.split()) for _, t in blocks) >= MIN_WORDS:
        parts.append(("README", *web.lay_out(blocks)))
    for path, body in zip(paths, loaded, strict=True):  # one at a time: PyMuPDF is not safe in several threads
        try:
            if b"%PDF-" in body[:1024]:
                parts.append((path, body, extract_pages(body, max_pages)))
        except AppError as e:
            log.info("a PDF in a repo was skipped: %s", e.code)

    data, pages, used = _join(parts, max_pages)
    if not pages:
        raise web.bad_link("This repo has no PDF that I can read, and its README has too little text.")
    pdfs = sum(name != "README" for name, _ in used)
    used = [text for _, text in used]
    shown = used if len(used) <= NAMED else [*used[:NAMED], f"and {len(used) - NAMED} more {'PDF' if len(used) - NAMED == 1 else 'PDFs'}"]
    note = f"From this repo: {', '.join(shown)}. Code is not read."
    if total > pdfs:
        left = total - pdfs
        note += f" {left} {'PDF was' if left == 1 else 'PDFs were'} left out. To use one, paste the link to that file or folder."
    return web.WebNotes(title, url, data, pages, note)


def read_file(repo: Repo, url: str, max_bytes: int, max_pages: int) -> web.WebNotes:
    """One file: a PDF, or a text such as notes.md."""
    name = repo.file.rsplit("/", 1)[-1]
    if name.lower().endswith(".pdf"):
        body = web.fetch(_raw(repo, repo.file), max_bytes)[2]
        if b"%PDF-" not in body[:1024]:
            raise web.bad_link("That file on GitHub is not a PDF that I can read.")
        return web.WebNotes(name, url, body, extract_pages(body, max_pages))
    if not re.search(r"\.(md|markdown|rst|adoc|asciidoc|org|textile)$", name, re.I):
        raise web.bad_link("On GitHub I read READMEs, text pages such as .md files, and PDFs, not code.")
    body = _api(f"{repo.api}/contents/{quote(repo.file)}?ref={quote(repo.ref, safe='')}", web.MAX_HTML, "application/vnd.github.html")
    blocks = read_markup(body or b"")
    if sum(len(t.split()) for _, t in blocks) < MIN_WORDS:
        raise web.bad_link("I could not find enough text in that file.")
    data, pages = web.lay_out(blocks)
    if len(pages) > max_pages:
        raise AppError(422, "too_many_pages", f"That page is too long. The limit is {max_pages} pages.")
    return web.WebNotes(name, url, data, pages)
