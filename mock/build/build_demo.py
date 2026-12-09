"""Write mock/platform.html: the mock version as one file that opens with a double-click.

The file holds the web app, the server's own Python code, the small libraries the server needs, and the mock
data folder (database, page text, page pictures). When it opens, the server starts inside the page.

    python mock/build/make_samples.py && python mock/build/seed.py && python mock/build/build_demo.py
"""
from __future__ import annotations

import base64
import importlib
import io
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # the mock/ folder
REPO = HERE.parent
DATA, WEB = HERE / "data", REPO / "app" / "web"
LIBRARIES = ("flask", "werkzeug", "jinja2", "markupsafe", "itsdangerous", "click", "blinker")     # pure Python; the server's only needs


def smaller(png: bytes) -> bytes:
    """A page picture in 48 colours: a third of the size, and still easy to read."""
    try:
        from PIL import Image
    except ImportError:
        return png
    out = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").quantize(colors=48).save(out, format="PNG", optimize=True)
    return out.getvalue()


def main() -> None:
    if not (DATA / "app.db").exists():
        sys.exit("Run mock/build/seed.py first.")
    if "--skip-web" not in sys.argv:
        subprocess.run("npm run build:standalone", cwd=WEB, shell=True, check=True)
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in LIBRARIES:
            root = Path(importlib.import_module(name).__file__).parent
            for p in root.rglob("*.py"):
                if "__pycache__" not in p.parts:
                    z.write(p, f"lib/{name}/{p.relative_to(root).as_posix()}")
        for base in ("app/__init__.py", "app/server", "pipeline/commonthread", "pipeline/config"):
            start = REPO / base
            for p in ([start] if start.is_file() else start.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts and p.suffix in (".py", ".json"):
                    z.write(p, f"app/{p.relative_to(REPO).as_posix()}")
        pictures = 0
        for p in sorted(DATA.rglob("*")):
            rel = p.relative_to(DATA).as_posix()
            if not p.is_file() or rel.startswith(("files/", "state/answers/")) or rel == "secret.key":
                continue                                  # the page text and pictures are enough; the original files stay behind
            if rel.startswith("samples/") and rel != "samples/index.json":
                continue
            if p.suffix == ".png":
                z.writestr(f"data/{rel}", smaller(p.read_bytes()))
                pictures += 1
            else:
                z.write(p, f"data/{rel}")
    page = (WEB / "dist-standalone" / "index.html").read_text(encoding="utf-8")
    assert "</body>" in page
    page = page.replace("<title>Common Thread: live</title>", "<title>Common Thread: mock</title>")
    page = page.replace("</body>", f'<script id="ct-bundle" type="application/octet-stream">{base64.b64encode(packed.getvalue()).decode()}</script>\n</body>')
    out = HERE / "platform.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"{out}: {out.stat().st_size / 1_000_000:.1f} MB, with {pictures} page pictures")


if __name__ == "__main__":
    main()
