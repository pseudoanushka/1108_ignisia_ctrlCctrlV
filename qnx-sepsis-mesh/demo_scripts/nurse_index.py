"""Build a local, page-bound paper index. Never ingest uploaded OCR documents."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import unicodedata


def project_root():
    import os
    if os.environ.get("NURSE_PROJECT_ROOT"):
        return Path(os.environ["NURSE_PROJECT_ROOT"]).resolve()
    for folder in Path(__file__).resolve().parents:
        if (folder / "qnx-sepsis-mesh").is_dir():
            return folder
    raise RuntimeError("Set NURSE_PROJECT_ROOT on a separate gateway")


def clean(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    return re.sub(r"\s+", " ", text).strip()


def build_index(root):
    from pypdf import PdfReader
    chunks, documents, skipped = [], [], []
    for category, folder in (("Challenge research", root / "physionet2019/papers"),
                             ("Local reference (unvalidated)", root / "backend/tools/RAG/DATA")):
        for path in sorted(folder.glob("*.pdf")):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            reader = PdfReader(path)
            doc_id = hashlib.sha256(str(path.relative_to(root)).encode()).hexdigest()[:16]
            title = clean(str((reader.metadata or {}).get("/Title", "")))
            if not title or title.lower() in ("untitled", "microsoft word") or len(title) > 250:
                title = path.stem
            documents.append(dict(id=doc_id, name=path.name, title=title, category=category,
                                  sha256=digest, pages=len(reader.pages)))
            for number, page in enumerate(reader.pages, 1):
                text = clean(page.extract_text() or "")
                words = text.split()
                if len(words) < 15:
                    skipped.append(dict(document=doc_id, page=number, reason="Insufficient embedded text"))
                    continue
                for start in range(0, len(words), 180):
                    part = " ".join(words[start:start + 220])
                    chunks.append(dict(id=f"{doc_id}-p{number}-{start}", document=doc_id,
                                       page=number, text=part))
                    if start + 220 >= len(words):
                        break
    if not chunks:
        raise ValueError("No paper text available")
    result = dict(version=1, chunk_words=220, overlap_words=40, documents=documents,
                  chunks=chunks, skipped_pages=skipped)
    out = root / ".local_data/nurse_rag/index.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out)
    print(json.dumps(dict(documents=len(documents), chunks=len(chunks), skipped_pages=len(skipped),
                          index_sha256=hashlib.sha256(out.read_bytes()).hexdigest())))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    build_index(project_root())
