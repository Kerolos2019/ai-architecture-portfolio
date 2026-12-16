"""Render an SVG to PNG at 2x with Playwright:  python render.py in.svg out.png"""
import re, sys
from playwright.sync_api import sync_playwright
svg = open(sys.argv[1]).read()
w, h = (int(float(v)) for v in re.search(r'width="([\d.]+)" height="([\d.]+)"', svg).groups())
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
    pg.set_content(f"<html><body style='margin:0'>{svg}</body></html>"); pg.wait_for_timeout(300)
    pg.screenshot(path=sys.argv[2], clip={"x": 0, "y": 0, "width": w, "height": h}); b.close()
