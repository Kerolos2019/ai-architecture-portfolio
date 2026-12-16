"""C2 — Service Deployment view (capstone). Builds on the Session 5 deployment view and adds the
Session 6 orchestrator bar (Airflow), observability & evals, and the read-only tool adapters (Section E).
One spec -> c2-deployment.drawio (editable) + c2-deployment.svg/png. Names match C1 and C3.
"""
import html, sys
from xml.sax.saxutils import escape

W, H = 1245, 900
DY = 50                       # everything below the orchestrator bar moves down by DY
FONT = "Inter, Helvetica, Arial, sans-serif"

PAL = {
    "svc":   ("#F2F7FD", "#2F6DB5"),   # service container
    "mod":   ("#FFFFFF", "#2F6DB5"),   # module inside a service
    "store": ("#FFF4DC", "#B7791F"),   # data store
    "guard": ("#FDECEC", "#C0392B"),   # safeguard
    "llm":   ("#F1ECFB", "#6B4FA3"),   # LLM layer
    "user":  ("#EEF7EE", "#2E7D32"),   # user / channel
    "side":  ("#F4F4F4", "#777777"),   # fallback / human loop / external
    "pii":   ("#FFF5F5", "#C0392B"),   # PII zone
    "orch":  ("#E7F5F2", "#1F7A6B"),   # orchestrator
}

boxes, containers, edges, badges, labels, texts = [], [], [], [], [], []

def sh(y):
    return y + DY if y >= 50 else y

def box(i, x, y, w, h, kind, lines, dashed=False, raw=False):
    boxes.append((i, x, y if raw else sh(y), w, h, kind, lines, dashed))

def container(x, y, w, h, kind, title, dashed=False):
    containers.append((x, sh(y), w, h, kind, title, dashed))

def edge(pts, dashed=False, both=False, color=None):
    edges.append(([(x, sh(y)) for x, y in pts], dashed, both, color))

def badge(x, y, t):
    badges.append((x, sh(y), t))

def label(x, y, t, anchor="middle"):
    labels.append((x, sh(y), t, anchor))

# ---------- boundary & containers ----------
container(165, 22, 917, 870, "svc", "IN-COUNTRY PRIVATE CLOUD · EGYPT · KUBERNETES", dashed=True)
container(345, 55, 415, 370, "svc", "QUERY (RAG) SERVICE · 3 replicas · stateless")
container(590, 455, 475, 145, "svc", "INGESTION SERVICE · workers 0–8 · autoscale on queue")
container(175, 722, 385, 113, "pii", "PII ZONE · Data Engineering · Phase 2 (contracts)", dashed=True)
texts.append((1165, 130, "Outside Egypt", 11, True, "middle", "#777"))

# ---------- users & edge ----------
box("agent", 15, 300, 130, 80, "user", ["Agent web app", "support & sales"])
box("back", 185, 300, 130, 80, "mod", ["Backend API", "auth · role", "conversation_id"])
box("chatdb", 185, 100, 130, 110, "store", ["Chatbot DB", "PostgreSQL", "conversation_id", "turns \u00b7 summary", "slots (JSON)"])

# ---------- Query service modules ----------
C1, C2, MW, MH = 365, 565, 185, 66
rows = [92, 172, 252, 332]
box("gate", C1, rows[0], MW, MH, "mod", ["Query parsing", "+ intent gate"])
box("tmpl", C2, rows[0], MW, MH, "side", ["Template replies", "small talk · cached"], dashed=True)
box("insg", C1, rows[1], MW, MH, "guard", ["Input safeguard", "injection · PII mask"])
box("ctx", C2, rows[1], MW, MH, "mod", ["Context builder", "window + summary", "rewrite / split query"])
box("qemb", C1, rows[2], MW, MH, "mod", ["Query embedding", "→ Shared Embedding Svc"])
box("rr", C2, rows[2], MW, MH, "mod", ["Reranker", "cross-encoder 20 → 5"])
box("outsg", C1, rows[3], MW, MH, "guard", ["Output safeguard", "citations · PII · grounding"])
box("fb", C2, rows[3], MW, MH, "side", ["Rule-based fallback", "FAQ store · excerpts", "token-free"], dashed=True)
for (bx, by, t) in [(C1, rows[0], "Q1"), (C1, rows[1], "Q2"), (C2, rows[1], "Q3"), (C1, rows[2], "Q4"),
                    (C2, rows[2], "Q6"), (C1, rows[3], "Q8")]:
    badge(bx + 2, by + 2, t)

# ---------- LLM layer ----------
box("gw", 790, 92, 280, 90, "llm", ["LLM Gateway", "provider adapters · circuit breaker", "Day 1: module inside Query Service"])
box("llm", 790, 212, 280, 100, "llm", ["Private LLM cluster (primary)", "vLLM · Qwen2.5-14B-Instruct", "2 × 80 GB GPU"])
box("hc", 790, 342, 280, 80, "side", ["Health checks & alerts", "probe every 10 s → on-call alert", "LLM · Vector DB · Embedding"])
box("ext", 1100, 92, 135, 100, "side", ["LLM provider", "(failover)", "Azure OpenAI", "pii:none only"], dashed=True)

# ---------- stores & shared services ----------
box("vdb", 345, 470, 215, 90, "store", ["Vector DB (Qdrant)", "dense + BM25 · snapshots", "Top-K 20 · acl filter"])
box("emb", 345, 600, 215, 90, "mod", ["Shared Embedding Service", "BGE-M3 · pinned v1 · CPU", "interactive + batch pools"])
box("router", 605, 490, 155, 95, "mod", ["Parse & OCR router", "text · VLM · OCR"])
box("chunk", 775, 490, 155, 95, "mod", ["Chunking + metadata", "doc_id · version · acl"])
box("review", 945, 490, 108, 95, "side", ["Human review", "queue", "conf < 0.85"], dashed=True)
box("obj", 605, 630, 155, 80, "store", ["Object storage", "clean bucket · versioned"])
box("reg", 775, 630, 155, 80, "store", ["Doc registry", "MongoDB · hash, chunks"])
box("upl", 945, 630, 120, 80, "user", ["Upload portal", "guides · brochures"])
box("raw", 190, 760, 140, 62, "pii", ["Raw contracts", "restricted bucket"], dashed=True)
box("hash", 355, 760, 190, 62, "pii", ["Hash-on-write job", "OCR + HMAC tokens"], dashed=True)

# ---------- capstone additions (Session 6 + Section E) ----------
box("airflow", 185, 48, 880, 36, "orch",
    ["Orchestrator — Airflow DAGs on their own cluster: ingestion batches · nightly sync · eval runs"], raw=True)
box("tools", 185, 420, 130, 86, "mod", ["Tool adapters", "read-only · RBAC", "HITL for writes"])
box("erp", 15, 420, 130, 86, "side", ["Inventory / ERP", "(read-only API)"], dashed=True)
box("obs", 185, 545, 130, 110, "side", ["Observability", "& evals", "Langfuse traces", "judge 10% · KPIs", "golden-set gate"])
edge([(345, 395), (300, 395), (300, 420)]); label(300, 388, "tools", "middle")
edge([(185, 463), (145, 463)]); label(165, 455, "read")

# ---------- edges ----------
edge([(145, 340), (185, 340)]); label(165, 330, "HTTPS")
edge([(315, 340), (345, 340)])
edge([(345, 155), (315, 155)], both=True); label(330, 145, "turns")
edge([(455, 425), (455, 470)]); badge(455, 447, "Q5")
edge([(345, 410), (332, 410), (332, 645), (345, 645)]); label(332, 590, "embed", "middle")
edge([(760, 137), (790, 137)]); badge(775, 137, "Q7")
edge([(930, 182), (930, 212)]); label(968, 200, "primary")
edge([(1070, 137), (1100, 137)], dashed=True); label(1085, 125, "failover")
edge([(930, 342), (930, 312)], dashed=True)
edge([(1005, 710), (1005, 780), (683, 780), (683, 710)]); badge(845, 780, "I1")
edge([(683, 630), (683, 585)]); badge(683, 608, "I2")
edge([(760, 537), (775, 537)])
edge([(930, 537), (945, 537)], dashed=True)
edge([(852, 585), (852, 630)])
edge([(590, 580), (575, 580), (575, 645), (560, 645)]); badge(575, 612, "I3")
edge([(590, 515), (560, 515)]); badge(575, 515, "I4")
edge([(330, 791), (355, 791)], dashed=True)
edge([(545, 791), (620, 791), (620, 710)], dashed=True); label(585, 778, "clean text only")

# ---------- legend ----------
legend = [("svc", "service (deployable)"), ("mod", "module / component"), ("store", "data store"),
          ("guard", "safeguard"), ("llm", "LLM layer"), ("side", "fallback / external"), ("orch", "orchestrator")]
LX, LY = 1100, 520

def svg():
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">',
         '<defs><marker id="ar" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto-start-reverse" '
         'markerUnits="userSpaceOnUse"><path d="M0,1 L9,5 L0,9 z" fill="#333"/></marker></defs>',
         f'<rect width="{W}" height="{H}" fill="#fff"/>']
    for x, y, w, h, kind, t, dashed in containers:
        f, s = PAL[kind]
        da = ' stroke-dasharray="7 4"' if dashed else ""
        fill = "#FBFCFE" if (kind == "svc" and dashed) else f
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{s}" stroke-width="1.6"{da}/>')
        o.append(f'<text x="{x+10}" y="{y+16}" font-size="11.5" font-weight="700" fill="{s}">{escape(t)}</text>')
    for pts, dashed, both, col in edges:
        d = " ".join(f"{x},{y}" for x, y in pts)
        da = ' stroke-dasharray="5 4"' if dashed else ""
        c = "#777" if dashed else "#333"
        ms = ' marker-start="url(#ar)"' if both else ""
        o.append(f'<polyline points="{d}" fill="none" stroke="{c}" stroke-width="1.6"{da} marker-end="url(#ar)"{ms}/>')
    for i, x, y, w, h, kind, lines, dashed in boxes:
        f, s = PAL[kind]
        da = ' stroke-dasharray="5 3"' if dashed else ""
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{f}" stroke="{s}" stroke-width="1.5"{da}/>')
        n = len(lines); lh = 14.5
        top = y + h / 2 - (n - 1) * lh / 2 + 4.3
        for k, line in enumerate(lines):
            fw = "700" if k == 0 else "400"
            fs = 12.5 if k == 0 else 11
            col = "#1d2733" if k == 0 else "#3a4652"
            o.append(f'<text x="{x+w/2}" y="{top+k*lh}" text-anchor="middle" font-size="{fs}" font-weight="{fw}" fill="{col}">{escape(line)}</text>')
    for x, y, t, a in labels:
        wdt = len(t) * 6 + 6
        x0 = x - wdt / 2 if a == "middle" else x
        o.append(f'<rect x="{x0}" y="{y-10}" width="{wdt}" height="14" fill="#fff" opacity="0.9"/>')
        o.append(f'<text x="{x0 + wdt/2}" y="{y+1}" text-anchor="middle" font-size="10.5" fill="#444">{escape(t)}</text>')
    for x, y, t in badges:
        o.append(f'<circle cx="{x}" cy="{y}" r="11" fill="#1d2733"/>')
        o.append(f'<text x="{x}" y="{y+3.6}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#fff">{t}</text>')
    for x, y, t, s, b, a, c in texts:
        o.append(f'<text x="{x}" y="{y}" text-anchor="{a}" font-size="{s}" font-weight="{"700" if b else "400"}" fill="{c}">{escape(t)}</text>')
    o.append(f'<text x="{LX}" y="{LY}" font-size="11.5" font-weight="700" fill="#1d2733">Legend</text>')
    for k, (kind, lab) in enumerate(legend):
        f, s = PAL[kind]
        y = LY + 14 + k * 22
        da = ' stroke-dasharray="4 2"' if kind == "side" else ""
        o.append(f'<rect x="{LX}" y="{y}" width="18" height="13" rx="3" fill="{f}" stroke="{s}"{da}/>')
        o.append(f'<text x="{LX+24}" y="{y+11}" font-size="10.5" fill="#444">{lab}</text>')
    y = LY + 14 + len(legend) * 22
    o.append(f'<circle cx="{LX+9}" cy="{y+7}" r="8" fill="#1d2733"/><text x="{LX+9}" y="{y+10}" text-anchor="middle" font-size="8" font-weight="700" fill="#fff">Q</text>')
    o.append(f'<text x="{LX+24}" y="{y+11}" font-size="10.5" fill="#444">query / ingest step</text>')
    o.append("</svg>")
    return "\n".join(o)


def drawio():
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    n = [0]
    def nid():
        n[0] += 1; return f"c{n[0]}"
    def geo(x, y, w, h):
        return f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
    q = {chr(34): "&quot;"}
    for x, y, w, h, kind, t, dashed in containers:
        f, s = PAL[kind]
        fill = "#FBFCFE" if (kind == "svc" and dashed) else f
        st = (f"rounded=1;arcSize=3;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={s};strokeWidth=1.6;"
              f"verticalAlign=top;align=left;spacingLeft=10;spacingTop=1;fontStyle=1;fontSize=11;fontColor={s};{'dashed=1;' if dashed else ''}")
        cells.append(f'<mxCell id="{nid()}" value="{escape(t)}" style="{st}" vertex="1" parent="1">{geo(x,y,w,h)}</mxCell>')
    for i, x, y, w, h, kind, lines, dashed in boxes:
        f, s = PAL[kind]
        val = "<b>" + html.escape(lines[0]) + "</b>" + "".join(
            '<br><font style="font-size:11px">' + html.escape(l) + "</font>" for l in lines[1:])
        st = (f"rounded=1;whiteSpace=wrap;html=1;fillColor={f};strokeColor={s};strokeWidth=1.5;fontSize=12;"
              f"fontColor=#1d2733;{'dashed=1;' if dashed else ''}")
        cells.append(f'<mxCell id="{i}" value="{escape(val, q)}" style="{st}" vertex="1" parent="1">{geo(x,y,w,h)}</mxCell>')
    for pts, dashed, both, col in edges:
        (sx, sy), (tx, ty) = pts[0], pts[-1]
        mids = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in pts[1:-1])
        c = "#777777" if dashed else "#333333"
        st = (f"endArrow=block;endFill=1;html=1;strokeColor={c};strokeWidth=1.6;rounded=0;"
              f"{'startArrow=block;startFill=1;' if both else ''}{'dashed=1;' if dashed else ''}")
        g = (f'<mxGeometry relative="1" as="geometry"><mxPoint x="{sx}" y="{sy}" as="sourcePoint"/>'
             f'<mxPoint x="{tx}" y="{ty}" as="targetPoint"/>' + (f'<Array as="points">{mids}</Array>' if mids else "") + "</mxGeometry>")
        cells.append(f'<mxCell id="{nid()}" value="" style="{st}" edge="1" parent="1">{g}</mxCell>')
    for x, y, t, a in labels:
        wdt = len(t) * 6 + 6
        cells.append(f'<mxCell id="{nid()}" value="{escape(t)}" style="text;html=1;align=center;fontSize=10;fontColor=#444444;'
                     f'labelBackgroundColor=#ffffff;" vertex="1" parent="1">{geo(x - wdt/2, y - 10, wdt, 14)}</mxCell>')
    for x, y, t in badges:
        cells.append(f'<mxCell id="{nid()}" value="{t}" style="ellipse;html=1;fillColor=#1d2733;strokeColor=none;fontColor=#ffffff;'
                     f'fontSize=9;fontStyle=1;" vertex="1" parent="1">{geo(x-11, y-11, 22, 22)}</mxCell>')
    for x, y, t, s, b, a, c in texts:
        wdt = len(t) * s * 0.62
        cells.append(f'<mxCell id="{nid()}" value="{escape(t)}" style="text;html=1;align=center;fontSize={s};fontStyle={1 if b else 0};'
                     f'fontColor={c};" vertex="1" parent="1">{geo(x - wdt/2, y - 13, wdt, 16)}</mxCell>')
    cells.append(f'<mxCell id="{nid()}" value="Legend" style="text;html=1;align=left;fontSize=11;fontStyle=1;" vertex="1" parent="1">{geo(LX, LY-13, 80, 16)}</mxCell>')
    for k, (kind, lab) in enumerate(legend):
        f, s = PAL[kind]
        y = LY + 14 + k * 22
        cells.append(f'<mxCell id="{nid()}" value="" style="rounded=1;fillColor={f};strokeColor={s};{"dashed=1;" if kind=="side" else ""}" vertex="1" parent="1">{geo(LX, y, 18, 13)}</mxCell>')
        cells.append(f'<mxCell id="{nid()}" value="{lab}" style="text;html=1;align=left;fontSize=10;fontColor=#444444;" vertex="1" parent="1">{geo(LX+22, y-2, 120, 16)}</mxCell>')
    return ('<mxfile host="app.diagrams.net"><diagram id="deploy" name="Mangawy Agent Assist - C2 Deployment">'
            f'<mxGraphModel dx="{W}" dy="{H}" grid="1" gridSize="10" guides="1" page="1" pageWidth="{W+20}" pageHeight="{H+20}" '
            'math="0" shadow="0"><root>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    open(f"{out}/c2-deployment.svg", "w").write(svg())
    open(f"{out}/c2-deployment.drawio", "w").write(drawio())
    print("ok")
