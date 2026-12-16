"""Render capstone HTML sources to PDF with headless Chromium (Playwright)."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

def build(src, out, landscape=False, slides=False):
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(Path(src).resolve().as_uri())
        pg.wait_for_load_state("networkidle")
        if slides:
            pg.pdf(path=out, width="13.333in", height="7.5in", print_background=True, prefer_css_page_size=True)
        else:
            pg.pdf(path=out, format="A4", print_background=True, prefer_css_page_size=True,
                   display_header_footer=True, header_template="<span></span>",
                   footer_template='<div style="font-size:7px;color:#667;width:100%;text-align:center">Mangawy Agent Assist · architecture document · <span class="pageNumber"></span>/<span class="totalPages"></span></div>')
        b.close()

if __name__ == "__main__":
    here = Path(__file__).parent
    build(here / "architecture-document.html", here.parent / "architecture-document.pdf")
    if (here / "walkthrough-slides.html").exists():
        build(here / "walkthrough-slides.html", here.parent / "walkthrough-slides.pdf", slides=True)
    print("built")
