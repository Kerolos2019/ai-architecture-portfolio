"""C3 — Dual-Path view (capstone): Path A offline ingestion vs Path B online inference.
Evolved from the Session 4 diagram; component names and step numbers (I1-I4, Q1-Q8) match C2.

One spec -> two outputs that look the same:
  * mangawy-rag-architecture.drawio  (editable in draw.io)
  * mangawy-rag-architecture.svg     (rendered to PNG/PDF with Playwright)
"""
import html, sys
from xml.sax.saxutils import escape

W, H = 1045, 780
FONT = "Inter, Helvetica, Arial, sans-serif"

PAL = {
    "proc":  ("#E8F1FB", "#2F6DB5"),   # processing step
    "store": ("#FFF4DC", "#B7791F"),   # data store
    "guard": ("#FDECEC", "#C0392B"),   # safeguard
    "user":  ("#EEF7EE", "#2E7D32"),   # user / channel
    "side":  ("#F4F4F4", "#777777"),   # short-circuit / human loop
    "llm":   ("#F1ECFB", "#6B4FA3"),   # LLM layer
}

boxes = []   # (id, x, y, w, h, kind, lines, dashed)
edges = []   # (points, dashed)
badges = []  # (x, y, text)
texts = []   # (x, y, text, size, bold, anchor, color)
lanes = []   # (x, y, w, h, fill, stroke, title)

def box(i, x, y, w, h, kind, lines, dashed=False):
    boxes.append((i, x, y, w, h, kind, lines, dashed))

def edge(pts, dashed=False, badge=None, at=None):
    edges.append((pts, dashed))
    if badge:
        if at is None:
            (x1, y1), (x2, y2) = pts[0], pts[1]
            at = ((x1 + x2) / 2, (y1 + y2) / 2)
        badges.append((at[0], at[1], badge))

# ---------------- lanes ----------------
lanes.append((8, 22, W - 16, 312, "#F7FAFE", "#9DB8D9",
              "PATH A — OFFLINE INGESTION · Ingestion Service   (Airflow DAG: batches + nightly sync)"))
lanes.append((8, 352, W - 16, 418, "#F6FBF6", "#A5CDA7",
              "PATH B — ONLINE INFERENCE · Query (RAG) Service   (per question · P95 ≤ 4 s)"))

# ---------------- Path A ----------------
src = [("srcd", 62, ["Digital PDFs", "crop guides, SOPs"]),
       ("srcs", 132, ["Scanned contracts", "via PII zone (HMAC)"]),
       ("srcb", 202, ["Brochures", "image-heavy leaflets"])]
for i, y, l in src:
    box(i, 20, y, 140, 58, "user", l)
box("blob", 190, 125, 125, 90, "store", ["Object storage", "clean bucket", "versioned"])
box("parse", 345, 110, 180, 120, "proc",
    ["Parse & OCR router", "digital → text extract", "scan → Arabic OCR",
     "brochure → VLM"])
box("review", 345, 258, 180, 52, "side", ["Human review queue", "OCR confidence < 0.85"], dashed=True)
box("chunk", 555, 110, 205, 120, "proc",
    ["Chunking + metadata", "section / product / clause", "doc_id · version · acl"])
box("reg", 555, 258, 205, 52, "store", ["Doc registry (MongoDB)", "doc_id → hash, chunk_ids"])
box("embed", 790, 110, 220, 120, "proc",
    ["Shared Embedding Service", "BGE-M3 · pinned v1", "batch pool: 8 CPU workers"])
box("vdb", 790, 292, 220, 96, "store",
    ["Vector DB (Qdrant)", "dense + BM25 → RRF", "Top-K 20 · acl filter"])

for _, y, _ in src:
    edge([(160, y + 29), (175, y + 29), (175, 170), (190, 170)])
badges.append((175, 118, "I1"))
edge([(315, 170), (345, 170)], badge="I2")
edge([(435, 230), (435, 258)], dashed=True)
edge([(525, 170), (555, 170)])
edge([(657, 230), (657, 258)], dashed=True)
edge([(760, 170), (790, 170)], badge="I3")
edge([(900, 230), (900, 292)], badge="I4")

# ---------------- Path B ----------------
box("tmpl", 285, 392, 165, 46, "side", ["Template replies", "small talk (~30%)"], dashed=True)
R1, R1H = 458, 90
box("agent", 15, R1, 110, R1H, "user", ["Agent web app", "support & sales"])
box("back", 145, R1, 120, R1H, "proc", ["Backend API", "auth · role", "conversation_id"])
box("gate", 285, R1, 145, R1H, "proc", ["Query parsing", "+ intent gate", "rules + classifier"])
box("insg", 450, R1, 145, R1H, "guard", ["Input safeguard", "injection · PII"])
box("ctx", 615, R1, 155, R1H, "proc", ["Context builder", "Chatbot DB history", "standalone query"])
box("qemb", 790, R1, 220, R1H, "proc", ["Query embedding", "→ Shared Embedding Service", "same BGE-M3 v1"])
R2, R2H = 612, 96
box("rr", 790, R2, 220, R2H, "proc", ["Reranker", "cross-encoder", "20 → top 5"])
box("llm", 550, R2, 210, R2H, "llm", ["LLM Gateway", "→ Private LLM cluster", "failover: pii:none only"])
box("outsg", 340, R2, 180, R2H, "guard", ["Output safeguard", "citations · PII mask",
                                           "else “I don’t know”"])
box("resp", 115, R2, 140, R2H, "user", ["Response", "answer + sources"])

c1, c2 = R1 + R1H / 2, R2 + R2H / 2
edge([(125, c1), (145, c1)])
edge([(265, c1), (285, c1)], badge="Q1")
edge([(357, R1), (357, 438)], dashed=True)
edge([(285, 415), (70, 415), (70, R1)], dashed=True)
edge([(430, c1), (450, c1)], badge="Q2")
edge([(595, c1), (615, c1)], badge="Q3")
edge([(770, c1), (790, c1)], badge="Q4")
edge([(900, R1), (900, 388)], badge="Q5", at=(900, 423))
edge([(1010, 340), (1030, 340), (1030, c2), (1010, c2)], badge="Q6", at=(1030, 500))
edge([(790, c2), (760, c2)], badge="Q7")
edge([(550, c2), (520, c2)], badge="Q8")
edge([(340, c2), (255, c2)])
edge([(115, c2), (70, c2), (70, R1 + R1H)])

# Query (RAG) Service container
container = (275, 448, 747, 284)
texts.append((1012, 725, "Query (RAG) Service — one deployable, 3 replicas", 11, True, "end", "#555"))

# legend
lx, ly = 22, 757
legend = [("proc", "processing"), ("store", "data store"), ("guard", "safeguard"), ("llm", "LLM layer"),
          ("side", "short-circuit / human loop")]

# ---------------- renderers ----------------
def svg():
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
         f'font-family="{FONT}">',
         '<defs><marker id="ar" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto" '
         'markerUnits="userSpaceOnUse"><path d="M0,1 L9,5 L0,9 z" fill="#333"/></marker></defs>',
         f'<rect width="{W}" height="{H}" fill="#fff"/>']
    for x, y, w, h, f, s, t in lanes:
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{f}" stroke="{s}" stroke-width="1.5"/>')
        o.append(f'<text x="{x+12}" y="{y+19}" font-size="12.5" font-weight="700" fill="#2b3a4a">{escape(t)}</text>')
    cx, cy, cw, ch = container
    o.append(f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="10" fill="none" stroke="#666" '
             f'stroke-width="1.3" stroke-dasharray="6 4"/>')
    for pts, dashed in edges:
        d = " ".join(f"{x},{y}" for x, y in pts)
        da = ' stroke-dasharray="5 4"' if dashed else ""
        col = "#777" if dashed else "#333"
        o.append(f'<polyline points="{d}" fill="none" stroke="{col}" stroke-width="1.6"{da} marker-end="url(#ar)"/>')
    for i, x, y, w, h, kind, lines, dashed in boxes:
        f, s = PAL[kind]
        da = ' stroke-dasharray="5 3"' if dashed else ""
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{f}" stroke="{s}" stroke-width="1.6"{da}/>')
        n = len(lines)
        lh = 15
        top = y + h / 2 - (n - 1) * lh / 2 + 4.5
        for k, line in enumerate(lines):
            fw = "700" if k == 0 else "400"
            fs = 13 if k == 0 else 11.5
            col = "#1d2733" if k == 0 else "#3a4652"
            o.append(f'<text x="{x+w/2}" y="{top+k*lh}" text-anchor="middle" font-size="{fs}" '
                     f'font-weight="{fw}" fill="{col}">{escape(line)}</text>')
    for x, y, t in badges:
        r = 12 if len(t) > 2 else 11
        o.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#1d2733"/>')
        o.append(f'<text x="{x}" y="{y+3.8}" text-anchor="middle" font-size="10" font-weight="700" fill="#fff">{t}</text>')
    for x, y, t, s, b, a, c in texts:
        o.append(f'<text x="{x}" y="{y}" text-anchor="{a}" font-size="{s}" font-weight="{"700" if b else "400"}" '
                 f'fill="{c}">{escape(t)}</text>')
    x = lx
    for kind, label in legend:
        f, s = PAL[kind]
        da = ' stroke-dasharray="4 2"' if kind == "side" else ""
        o.append(f'<rect x="{x}" y="{ly-10}" width="16" height="12" rx="3" fill="{f}" stroke="{s}"{da}/>')
        o.append(f'<text x="{x+22}" y="{ly}" font-size="11" fill="#444">{label}</text>')
        x += 22 + len(label) * 6.2 + 18
    o.append("</svg>")
    return "\n".join(o)


def drawio():
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    n = [0]
    def nid():
        n[0] += 1
        return f"c{n[0]}"
    def geo(x, y, w, h):
        return f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
    for x, y, w, h, f, s, t in lanes:
        st = (f"rounded=1;arcSize=3;whiteSpace=wrap;html=1;fillColor={f};strokeColor={s};strokeWidth=1.5;"
              "verticalAlign=top;align=left;spacingLeft=10;spacingTop=2;fontStyle=1;fontSize=12;fontColor=#2b3a4a;")
        cells.append(f'<mxCell id="{nid()}" value="{escape(t)}" style="{st}" vertex="1" parent="1">{geo(x,y,w,h)}</mxCell>')
    cx, cy, cw, ch = container
    cells.append(f'<mxCell id="{nid()}" value="" style="rounded=1;arcSize=4;fillColor=none;strokeColor=#666666;'
                 f'dashed=1;strokeWidth=1.3;" vertex="1" parent="1">{geo(cx,cy,cw,ch)}</mxCell>')
    for i, x, y, w, h, kind, lines, dashed in boxes:
        f, s = PAL[kind]
        val = "<b>" + html.escape(lines[0]) + "</b>" + "".join(
            '<br><font style="font-size:11px">' + html.escape(l) + "</font>" for l in lines[1:])
        st = (f"rounded=1;whiteSpace=wrap;html=1;fillColor={f};strokeColor={s};strokeWidth=1.6;"
              f"fontSize=13;fontColor=#1d2733;{'dashed=1;' if dashed else ''}")
        cells.append(f'<mxCell id="{i}" value="{escape(val, {chr(34): "&quot;"})}" style="{st}" vertex="1" '
                     f'parent="1">{geo(x,y,w,h)}</mxCell>')
    for pts, dashed in edges:
        (sx, sy), (tx, ty) = pts[0], pts[-1]
        mids = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in pts[1:-1])
        col = "#777777" if dashed else "#333333"
        st = f"endArrow=block;endFill=1;html=1;strokeColor={col};strokeWidth=1.6;rounded=0;{'dashed=1;' if dashed else ''}"
        g = (f'<mxGeometry relative="1" as="geometry"><mxPoint x="{sx}" y="{sy}" as="sourcePoint"/>'
             f'<mxPoint x="{tx}" y="{ty}" as="targetPoint"/>'
             + (f'<Array as="points">{mids}</Array>' if mids else "") + "</mxGeometry>")
        cells.append(f'<mxCell id="{nid()}" value="" style="{st}" edge="1" parent="1">{g}</mxCell>')
    for x, y, t in badges:
        r = 12 if len(t) > 2 else 11
        cells.append(f'<mxCell id="{nid()}" value="{t}" style="ellipse;html=1;fillColor=#1d2733;strokeColor=none;'
                     f'fontColor=#ffffff;fontSize=10;fontStyle=1;" vertex="1" parent="1">'
                     f'{geo(x-r, y-r, 2*r, 2*r)}</mxCell>')
    for x, y, t, s, b, a, c in texts:
        w = len(t) * s * 0.6
        x0 = x - w if a == "end" else x
        cells.append(f'<mxCell id="{nid()}" value="{escape(t)}" style="text;html=1;align={"right" if a=="end" else "left"};'
                     f'fontSize={s};fontStyle={1 if b else 0};fontColor={c};" vertex="1" parent="1">'
                     f'{geo(x0, y-14, w, 18)}</mxCell>')
    x = lx
    for kind, label in legend:
        f, s = PAL[kind]
        cells.append(f'<mxCell id="{nid()}" value="" style="rounded=1;fillColor={f};strokeColor={s};'
                     f'{"dashed=1;" if kind=="side" else ""}" vertex="1" parent="1">{geo(x, ly-10, 16, 12)}</mxCell>')
        cells.append(f'<mxCell id="{nid()}" value="{label}" style="text;html=1;align=left;fontSize=11;fontColor=#444444;" '
                     f'vertex="1" parent="1">{geo(x+20, ly-13, len(label)*6.2+10, 16)}</mxCell>')
        x += 22 + len(label) * 6.2 + 18
    return ('<mxfile host="app.diagrams.net"><diagram id="rag" name="Mangawy Agent Assist - C3 Dual-Path">'
            f'<mxGraphModel dx="{W}" dy="{H}" grid="1" gridSize="10" guides="1" page="1" pageWidth="{W+20}" '
            f'pageHeight="{H+20}" math="0" shadow="0"><root>' + "".join(cells) +
            "</root></mxGraphModel></diagram></mxfile>")


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    open(f"{out}/c3-dual-path.svg", "w").write(svg())
    open(f"{out}/c3-dual-path.drawio", "w").write(drawio())
    print("ok")
