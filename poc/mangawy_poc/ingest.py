"""Path A — Offline Ingestion Service.

Steps (same names as the C3 diagram):
  PII zone hash-on-write  ->  Object storage (clean)  ->  Parse & OCR router
  ->  Chunking + metadata  ->  Shared Embedding Service  ->  Vector DB  (+ Doc registry)
"""
import hashlib
import json
import re
from pathlib import Path

from . import config
from .embedding import EmbeddingService
from .pii import contains_pii, hash_on_write
from .vectorstore import open_store

DATA = Path(__file__).resolve().parent.parent / "data"
STORE = DATA / "store"


# ---------- PII zone (Data Engineering, Phase 2 contracts) ----------
def pii_zone_job(manifest: dict) -> list[str]:
    """Hash-on-write: raw contracts -> clean bucket. The RAG pipeline only reads the clean bucket."""
    log = []
    for doc in manifest["documents"]:
        src = doc.get("pii_zone_source")
        if not src:
            continue
        clean, n = hash_on_write((DATA / src).read_text(encoding="utf-8"))
        clean = clean.replace("(OCR output, raw — PII zone only, never read by the RAG pipeline)",
                              "(clean copy — personal data tokenised by Data Engineering)")
        out = DATA / doc["path"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(clean, encoding="utf-8")
        log.append(f"PII zone: {doc['doc_id']} -> {n} values tokenised (HMAC) -> clean bucket")
    return log


# ---------- Parse & OCR router: one reader per source type ----------
def parse_guide(text: str, doc: dict) -> list[dict]:
    title = text.splitlines()[0].lstrip("# ").strip()
    parts = re.split(r"\n(?=## )", text)
    chunks = []
    for part in parts[1:]:
        heading, _, body = part.partition("\n")
        heading = heading.lstrip("# ").strip()
        chunks.append({"section": heading.split(" ")[0],
                       "text": f"{title} > {heading}. {' '.join(body.split())}"})
    return chunks


def validate_brochure(b: dict) -> list[str]:
    errors = []
    if not b.get("product"):
        errors.append("missing product")
    if not b.get("doses"):
        errors.append("missing doses")
    if not b.get("registration_no"):
        errors.append("missing registration number")
    for d in b.get("doses", []):
        kg = d.get("dose_kg_per_feddan")
        if kg is not None and not (1 <= kg <= 200):
            errors.append(f"implausible dose {kg} kg/feddan")
    return errors


def parse_brochure(text: str, doc: dict) -> list[dict]:
    b = json.loads(text)
    errs = validate_brochure(b)
    if errs:
        raise ValueError(f"{doc['doc_id']}: validation failed {errs} -> human review queue")
    doses = []
    for d in b["doses"]:
        if "dose_kg_per_feddan" in d:
            doses.append(f"{d['crop'].capitalize()}: {d['dose_kg_per_feddan']} kg per feddan in {d['applications']} applications.")
        else:
            doses.append(f"{d['crop'].capitalize()} ({d['target']}): {d['dose_g_per_100l']} g per 100 L water, up to {d['applications']} applications.")
    text = (f"{b['supplier']} brochure — {b['product']}, {b['form']}. " + " ".join(doses) +
            " Warnings: " + "; ".join(b["warnings"]) + f". Registration no. {b['registration_no']}.")
    return [{"product": b["product"], "text": text}]


CLAUSE = re.compile(r"\n(?=Clause \d+)")


def parse_contract(text: str, doc: dict) -> list[dict]:
    chunks = []
    for part in CLAUSE.split(text)[1:]:
        m = re.match(r"Clause (\d+)", part)
        refers = [int(x) for x in re.findall(r"Clause (\d+)", part)[1:]]
        chunks.append({"clause": int(m.group(1)), "refers_to": refers,
                       "text": f"Contract-farming agreement — {' '.join(part.split())}"})
    numbers = [c["clause"] for c in chunks]
    if numbers != sorted(numbers):
        raise ValueError(f"{doc['doc_id']}: clause numbers out of order -> human review queue")
    return chunks


ROUTER = {"guide": parse_guide, "brochure": parse_brochure, "contract": parse_contract}


# ---------- Ingestion run ----------
def run(store_dir: Path = STORE) -> dict:
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    log = pii_zone_job(manifest)
    emb = EmbeddingService()
    vdb = open_store(store_dir, emb)                             # local JSON or Pinecone (+ mirror)
    reg_path = store_dir / f"registry-{emb.slug}{'-pinecone' if config.PINECONE_API_KEY else ''}.json"
    registry = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.exists() else {}
    stats = {"new": 0, "updated": 0, "unchanged": 0, "review": 0, "chunks": 0}

    for doc in manifest["documents"]:
        if not doc.get("approved"):
            continue
        raw = (DATA / doc["path"]).read_text(encoding="utf-8")
        sha = hashlib.sha256(raw.encode()).hexdigest()
        prev = registry.get(doc["doc_id"])
        if prev and prev["sha256"] == sha:
            stats["unchanged"] += 1
            continue
        try:
            chunks = ROUTER[doc["source_type"]](raw, doc)
        except ValueError as e:
            stats["review"] += 1
            log.append(f"REVIEW QUEUE: {e}")
            continue
        if any(contains_pii(c["text"]) for c in chunks):           # never index raw PII
            stats["review"] += 1
            log.append(f"BLOCKED: {doc['doc_id']} still contains PII")
            continue
        version = (prev["version"] + 1) if prev else 1
        vdb.delete_doc(doc["doc_id"], prev["chunk_ids"] if prev else None)   # delta sync: old version out
        ids, payloads = [], []
        for i, c in enumerate(chunks):
            cid = f"{doc['doc_id']}#c{i + 1}"
            payloads.append({"chunk_id": cid, "doc_id": doc["doc_id"], "version": version,
                             "source_type": doc["source_type"], "acl": doc["acl"],
                             "contains_pii": "redacted" if doc.get("pii_zone_source") else "none",
                             **{k: v for k, v in c.items()}})
            ids.append(cid)
        vectors = emb.embed_many([p["text"] for p in payloads])        # batch embedding pool
        vdb.upsert_many(list(zip(vectors, payloads)))
        registry[doc["doc_id"]] = {"sha256": sha, "version": version, "chunk_ids": ids}
        stats["updated" if prev else "new"] += 1
        stats["chunks"] += len(ids)
        log.append(f"{'UPDATED' if prev else 'NEW'}: {doc['doc_id']} v{version} -> {len(ids)} chunks")

    store_dir.mkdir(parents=True, exist_ok=True)
    vdb.flush(expected=sum(len(r["chunk_ids"]) for r in registry.values()))
    reg_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return {"stats": stats, "log": log, "model": f"{emb.model_id}/{emb.dim}", "backend": vdb.backend}


if __name__ == "__main__":
    out = run()
    for line in out["log"]:
        print(line)
    print(out["stats"], "| embedding model:", out["model"])
