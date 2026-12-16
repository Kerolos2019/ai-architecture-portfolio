"""C1 — System Context view (capstone). Who uses the system and which external systems it touches.\nOriginal C2 note: Builds on the Session 5 deployment view and adds the
Session 6 orchestrator bar (Airflow), observability & evals, and the read-only tool adapters (Section E).
One spec -> c1-context.drawio (editable) + c1-context.svg/png. Names match C1 and C3.
"""
import html, sys
from xml.sax.saxutils import escape

W, H = 1245, 580
DY = 0                       # everything below the orchestrator bar moves down by DY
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
    "sys":   ("#DCE9F8", "#1F4E8C"),   # the system in scope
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

# ---------- C1 context ----------
box("sys", 470, 250, 305, 130, "sys", ["Mangawy Agent Assist", "RAG assistant for crop guides,", "brochures and contracts",
                                       "hosted in Egypt · read-only"])
people = [("agents", 60, ["Support & sales agents", "ask during farmer calls"]),
          ("contracts", 330, ["Contracts team", "contract clause questions"]),
          ("agro", 600, ["Agronomists", "approve content · escalations"]),
          ("owners", 870, ["Document owners", "upload guides & brochures"])]
for i, x, l in people:
    box(i, x, 60, 200, 80, "user", l)
box("farmers", 15, 270, 170, 70, "side", ["Farmers & partners", "phone the agents"], dashed=True)
edge([(100, 270), (100, 140)], dashed=True); label(100, 215, "calls")
edge([(160, 140), (160, 215), (500, 215), (500, 250)]); label(330, 209, "questions, answers + sources")
edge([(430, 140), (430, 195), (560, 195), (560, 250)])
edge([(700, 140), (700, 195), (685, 195), (685, 250)], both=True)
edge([(970, 140), (970, 215), (745, 215), (745, 250)]); label(870, 209, "uploads (Airflow ingestion)")
label(700, 165, "review queue, escalations")

ext = [("pii", 40, ["Data Engineering PII zone", "scanned contracts → HMAC tokens"], "pii"),
       ("erp", 330, ["Inventory / ERP", "read-only stock lookups"], "side"),
       ("idp", 580, ["Identity provider (SSO)", "login · roles (RBAC)"], "side"),
       ("llmext", 830, ["LLM provider (failover)", "outside Egypt · pii:none only"], "side")]
for i, x, l, k in ext:
    box(i, x, 470, 220, 80, k, l, dashed=(i == "llmext"))
edge([(520, 380), (520, 420), (150, 420), (150, 470)]); label(300, 414, "reads clean documents")
edge([(580, 380), (580, 440), (440, 440), (440, 470)]); label(470, 458, "tool calls")
edge([(665, 380), (665, 440), (690, 440), (690, 470)]); label(735, 458, "roles")
edge([(725, 380), (725, 420), (940, 420), (940, 470)], dashed=True); label(860, 414, "failover only")

# ---------- legend ----------
legend = [("sys", "the system"), ("user", "person / role"), ("side", "external system"), ("pii", "PII zone (Data Eng.)")]
LX, LY = 1090, 300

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
    return ('<mxfile host="app.diagrams.net"><diagram id="deploy" name="Mangawy Agent Assist - C1 Context">'
            f'<mxGraphModel dx="{W}" dy="{H}" grid="1" gridSize="10" guides="1" page="1" pageWidth="{W+20}" pageHeight="{H+20}" '
            'math="0" shadow="0"><root>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    open(f"{out}/c1-context.svg", "w").write(svg())
    open(f"{out}/c1-context.drawio", "w").write(drawio())
    print("ok")
