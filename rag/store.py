from __future__ import annotations
import hashlib, os, re
from pathlib import Path
import fitz
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
import chromadb
from sentence_transformers import SentenceTransformer

_MODEL_NAME = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
_model = None
_client = None
_collection = None

def _vector_store():
    global _client, _collection
    if _client is None:
        _client = chromadb.PersistentClient(path=os.getenv("CHROMA_DIR", "data/chroma"))
        _collection = _client.get_or_create_collection("studymate_passages", metadata={"hnsw:space":"cosine"})
    return _collection

def _resources():
    global _model
    if _model is None:
        _model = SentenceTransformer(_MODEL_NAME)
    return _model, _vector_store()

def extract_pdf(data: bytes, filename: str) -> list[dict]:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
        pages = []
        for i, page in enumerate(doc, 1):
            text = re.sub(r"\s+", " ", page.get_text("text")).strip()
            if text: pages.append({"source": Path(filename).name, "page": i, "text": text})
        doc.close()
        if not pages: raise ValueError("No readable text found. This file may be scanned; OCR is not included.")
        return pages
    except Exception as exc:
        if isinstance(exc, ValueError): raise
        raise ValueError(f"Could not read PDF {filename}: {exc}") from exc

def _chunks(pages: list[dict], size: int = 1000, overlap: int = 150):
    result=[]
    for p in pages:
        start=0
        while start < len(p["text"]):
            end=min(len(p["text"]), start+size)
            chunk=p["text"][start:end].strip()
            if chunk: result.append({**p,"text":chunk})
            if end == len(p["text"]): break
            start=end-overlap
    return result

def add_pdf(data: bytes, filename: str) -> dict:
    pages=extract_pdf(data, filename); chunks=_chunks(pages)
    model, col = _resources()
    digest=hashlib.sha256(data).hexdigest()[:12]
    ids=[f"{digest}-{i}" for i in range(len(chunks))]
    vectors=model.encode([c["text"] for c in chunks], normalize_embeddings=True).tolist()
    col.upsert(ids=ids, embeddings=vectors, documents=[c["text"] for c in chunks], metadatas=[{"source":c["source"],"page":c["page"],"digest":digest} for c in chunks])
    return {"source":Path(filename).name,"pages":len(pages),"chunks":len(chunks),"digest":digest}

def list_documents() -> list[dict]:
    col=_vector_store()
    rows=col.get(include=["metadatas"])
    docs={}
    for m in rows.get("metadatas") or []:
        docs.setdefault(m["source"],set()).add(m["page"])
    return [{"source":name,"pages":len(pages)} for name,pages in sorted(docs.items())]

def remove_document(filename: str) -> None:
    col=_vector_store(); col.delete(where={"source":Path(filename).name})

def retrieve(query: str, k: int = 8, source: str | None = None) -> list[dict]:
    model,col=_resources()
    where={"source":Path(source).name} if source else None
    res=col.query(query_embeddings=[model.encode(query, normalize_embeddings=True).tolist()], n_results=k, where=where, include=["documents","metadatas","distances"])
    result=[]
    for doc,meta,dist in zip(res["documents"][0],res["metadatas"][0],res["distances"][0]):
        result.append({"text":doc,"source":meta["source"],"page":int(meta["page"]),"score":1-float(dist)})
    return result

def format_context(rows: list[dict]) -> str:
    return "\n\n".join(f"[{r['source']} | page {r['page']} | similarity {r['score']:.3f}]\n{r['text']}" for r in rows)

def citation_issues(text: str, passages: list[dict]) -> list[str]:
    valid={(p["source"],int(p["page"])) for p in passages}
    citations=re.findall(r"\[([^\],]+),\s*p\.?\s*(\d+)\]",text,flags=re.IGNORECASE)
    issues=[]
    if not citations: issues.append("No citations in the required [filename, p. N] format were found.")
    for source,page in citations:
        if (source.strip(),int(page)) not in valid: issues.append(f"Citation does not match retrieved evidence: {source.strip()}, page {page}.")
    return issues
