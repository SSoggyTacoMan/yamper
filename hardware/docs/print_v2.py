# /// script
# requires-python = ">=3.11"
# dependencies = ["markdown-it-py==4.4.0", "playwright==1.66.1"]
# ///
"""Run `uv run hardware/docs/print_v2.py` with Google Chrome installed."""

import re
from pathlib import Path
from urllib.parse import urljoin

from markdown_it import MarkdownIt
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "V2_BUILD.md"
ONLINE = "https://github.com/SSoggyTacoMan/yamper/blob/yamper/v2/hardware/docs/"


def booklet():
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    sections = re.split(r"(?m)(?=^## )", SOURCE.read_text(encoding="utf-8"))
    pages = []
    for number, source in enumerate(sections, 1):
        body = md.render(source)
        body = body.replace(f"<h2>{number:02} / ", f"<h2><span>{number:02} / </span>")
        body = body.replace("[ ] ", '<span class="check"></span> ')
        body = re.sub(r'href="([^"]+)"', lambda m: f'href="{urljoin(ONLINE, m[1])}"', body)
        pages.append(f"""<section>
        <header><b>YAMPER / V2</b>DIRECT USB-C<span>BUILD GUIDE</span></header>
        <article>{body}</article>
        <footer>H669 &nbsp; / &nbsp; PROTOTYPE &nbsp; / &nbsp; NO BATTERY
        <span>UNPLUG BEFORE REWIRING</span><b>{number:02}</b></footer></section>""")
    for sheet in ("v2", "v2-power"):
        pages.append(f'<section class="map"><img src="../wiring/{sheet}.svg"></section>')
    css = SOURCE.with_suffix(".css").read_text(encoding="utf-8")
    return f"""<!doctype html><meta charset="utf-8"><title>Build Yamper V2 / Direct USB-C</title>
        <base href="{HERE.as_uri()}/"><style>{css}</style>{"".join(pages)}"""


def main():
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome")
        page = browser.new_page(offline=True)
        page.goto(SOURCE.as_uri())
        page.set_content(booklet())
        page.emulate_media(media="print")
        page.evaluate("document.fonts.ready")
        broken = page.evaluate(
            "Array.from(document.images).filter(i=>!i.naturalWidth).map(i=>i.src)"
        )
        if broken:
            raise ValueError(f"Missing images: {broken}")
        for i, article in enumerate(page.locator("article").all(), 1):
            spare = article.evaluate(
                "a => a.nextElementSibling.getBoundingClientRect().top"
                " - a.getBoundingClientRect().bottom"
            )
            print(f"Page {i}: {spare:.0f} px clear of footer")
            if spare < 8:
                raise ValueError(f"Shorten page {i} before printing")
        page.pdf(path=SOURCE.with_suffix(".pdf"), prefer_css_page_size=True, print_background=True)
        browser.close()


if __name__ == "__main__":
    main()
