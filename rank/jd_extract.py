import json
from pathlib import Path

from docx import Document


def extract_jd(docx_path: str | Path, out_path: str | Path) -> dict:
    docx_path = Path(docx_path)
    out_path = Path(out_path)

    document = Document(docx_path)

    metadata = []
    sections = []
    current = None

    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            continue

        if para.style.name.startswith("Heading"):
            current = {"title": text, "content": []}
            sections.append(current)
        elif current is None:
            metadata.append(text)
        else:
            current["content"].append(text)
    sections.pop()

    result = {"metadata": metadata, "sections": sections}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w") as f:
        json.dump(result, f, indent=4)

    return result
