"""One-shot local OCR worker. Upload bytes enter via stdin; JSON leaves via stdout.

No document files, provider calls, telemetry writes or patient database access.
"""
from contextlib import closing
import io
import json
import re
import socket
import sys
import warnings

from nurse_index import project_root

ROOT = project_root()
sys.path.insert(0, str(ROOT / ".local_data/nurse_deps"))


def deny_network(*args, **kwargs):
    raise RuntimeError("OCR worker network access is disabled")


def fields_from_text(text):
    # Conservative extraction: preserve strings and source lines, never infer units.
    names = r"(?:lactate|glucose|creatinine|bilirubin|platelets?|WBC|hemoglobin|haemoglobin|sodium|potassium|heart rate|HR|MAP|SpO2|temperature|respiratory rate)"
    pattern = re.compile(r"^\s*(?P<name>" + names + r")\s*[:=]?\s+(?P<value>[<>≤≥]?\s*-?\d+(?:[.,]\d+)?)\s*(?P<unit>mmol/L|mg/dL|g/dL|mmHg|bpm|breaths/min|/min|%|°C|C|K/uL|10\^9/L)?(?:\s|$)", re.I)
    result = []
    for line in text.splitlines():
        match = pattern.search(line)
        if match:
            result.append(dict(name=match["name"], value=match["value"],
                               unit=match["unit"] or "Not identified", source=line[:500],
                               review_required=True))
    return result[:100]


def extract(raw, media):
    from PIL import Image, ImageOps
    import numpy as np
    Image.MAX_IMAGE_PIXELS = 12_000_000
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    engine = None

    def image_text(image):
        nonlocal engine
        if image.width * image.height > 12_000_000 or min(image.size) < 20:
            raise ValueError("Unsupported image dimensions")
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((2400, 2400))
        if engine is None:
            from rapidocr import RapidOCR
            models = ROOT / ".local_data/nurse_deps/rapidocr/models"
            params = {"Global.log_level": "error", "Global.text_score": .35,
                      "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                      "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                      "Det.model_path": str(models / "PP-OCRv6_det_small.onnx"),
                      "Rec.model_path": str(models / "PP-OCRv6_rec_small.onnx"),
                      "Cls.model_path": str(models / "ch_ppocr_mobile_v2.0_cls_mobile.onnx")}
            engine = RapidOCR(params=params)
        output = engine(np.array(image))
        lines = []
        if output.txts is not None:
            for text, score in zip(output.txts, output.scores):
                confidence = float(score)
                lines.append(dict(text=str(text), confidence=round(confidence, 3),
                                  review_required=confidence < .90))
        return lines

    pages = []
    if media == "application/pdf":
        if not raw.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF")
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(raw) as pdf:
            if not 1 <= len(pdf) <= 5:
                raise ValueError("PDF must contain one to five pages")
            for i in range(len(pdf)):
                with closing(pdf[i]) as page:
                    with closing(page.get_textpage()) as textpage:
                        embedded = textpage.get_text_range()
                    if len(embedded.strip()) >= 30:
                        lines = [dict(text=line, confidence=None, review_required=True)
                                 for line in embedded.splitlines() if line.strip()]
                        method = "PDF text"
                    else:
                        scale = min(2, 2400 / max(page.get_size()))
                        bitmap = page.render(scale=scale)
                        try:
                            lines = image_text(bitmap.to_pil())
                        finally:
                            bitmap.close()
                        method = "Local OCR"
                pages.append(dict(page=i + 1, method=method, lines=lines))
    else:
        formats = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
        with Image.open(io.BytesIO(raw)) as image:
            if image.format != formats.get(media) or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Mismatched or animated image")
            pages.append(dict(page=1, method="Local OCR", lines=image_text(image)))
    total = 0
    for page in pages:
        page["text"] = "\n".join(line["text"] for line in page["lines"])
        total += len(page["text"])
        if total > 60000:
            raise ValueError("Too much document text")
        page["fields"] = fields_from_text(page["text"])
    return dict(pages=pages, review_required=True, stored=False,
                notice="Verify every extracted value against the original. Nothing is added to patient monitoring or the paper library.")


if __name__ == "__main__":
    # Defense in depth against accidental Python HTTP calls or model downloads.
    class LocalSocket(socket.socket):
        connect = deny_network
        connect_ex = deny_network
    socket.socket = LocalSocket
    socket.create_connection = deny_network
    try:
        raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
        if not 0 < len(raw) <= 8 * 1024 * 1024:
            raise ValueError("Invalid size")
        response = extract(raw, sys.argv[1])
        sys.stdout.buffer.write(json.dumps(response, allow_nan=False).encode("utf-8"))
    except Exception:
        sys.stdout.buffer.write(b'{"error":"Document could not be read"}')
        sys.exit(1)
