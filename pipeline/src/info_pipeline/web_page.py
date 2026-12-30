import re
from contextlib import suppress

from bs4 import BeautifulSoup

DECLARED = re.compile(rb"""(?:charset|encoding)\s*=\s*["']?\s*([\w-]+)""", re.IGNORECASE)
ENCODINGS = ("utf-8", "cp932", "euc_jp")
BROKEN_ALLOWED = 3
XML_DECLARATION = re.compile(r"^\s*<\?xml[^>]*\?>")
NOT_TEXT = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def page_text(html: bytes | str) -> str:
    if isinstance(html, str):
        return _plain(html)
    found = DECLARED.search(html[:4096])
    declared = found[1].decode().lower() if found else ""
    declared = {"shift_jis": "cp932", "x-sjis": "cp932"}.get(declared, declared)
    if declared:
        with suppress(LookupError):
            text = html.decode(declared, "replace")
            if text.count("\ufffd") <= max(BROKEN_ALLOWED, len(text) // 200):
                return _plain(text)
    for encoding in ENCODINGS:
        with suppress(UnicodeDecodeError):
            return _plain(html.decode(encoding))
    return _plain(html.decode("utf-8", "replace"))


def _plain(text: str) -> str:
    return NOT_TEXT.sub("", XML_DECLARATION.sub("", text.removeprefix("\ufeff")))


def read_html(html: bytes | str) -> BeautifulSoup:
    return BeautifulSoup(page_text(html), "lxml")
