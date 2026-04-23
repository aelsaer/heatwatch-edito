from pathlib import Path


def load_index_html() -> str:
    path = Path(__file__).resolve().parent / "static" / "index.html"
    return path.read_text(encoding="utf-8")
