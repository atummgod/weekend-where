"""Audit the exact public release and embedded seed before deployment."""

import gzip
import json
from pathlib import Path
import re
import sys

from build import REJECT, ROOT, SEED, SOURCES, read_state
from photos import REGISTRY, picture_for, verified_photos

EXPECTED = {
    "index.html", "app.js", "logic.js", "style.css", "sources.html",
    "assets/apple-touch-icon.png", REGISTRY, "sources.js", "photos-sw.js",
    "data/catalog.json", "data/state.json", "data/status.json",
}
PRIVATE_DATA_MARKERS = re.compile(r"(?i)(?:MASTER_CONTEXT\.md|KM AI OS|保存本機快取|/api/refresh|read:org|gho_[A-Za-z0-9]{20,})")


def validate(site):
    photos, variants = verified_photos(site)
    files = {file.relative_to(site).as_posix() for file in site.rglob("*") if file.is_file()}
    if files != EXPECTED | variants:
        raise ValueError("unexpected files: " + ", ".join(sorted(files ^ (EXPECTED | variants))))
    for name in files:
        file = site / name
        if file.is_symlink():
            raise ValueError("release contains a symbolic link")
        if file.suffix in {".html", ".js", ".css", ".json"}:
            content = file.read_text(encoding="utf-8")
            if REJECT.search(content) or PRIVATE_DATA_MARKERS.search(content):
                raise ValueError(f"unexpected local identifier in {name}")
    page, app = (site / "index.html").read_text("utf-8"), (site / "app.js").read_text("utf-8")
    assert "img-src 'self' data:" in page and "form-action 'none'" in page
    assert "./data/catalog.json" in app and "localStorage.setItem" in app
    assert 'method: "POST"' not in app and 'navigator.sendBeacon' not in app
    payload = read_state((site / "data/state.json").read_bytes())
    if SEED.exists():
        read_state(gzip.decompress(SEED.read_bytes()))
    catalog = json.loads((site / "data/catalog.json").read_bytes())
    status = json.loads((site / "data/status.json").read_bytes())
    assert status == {key: catalog[key] for key in ("updatedAt", "mediaRevision", "sources")}
    refs = {(key, item["sources"][0]["id"]) for key in SOURCES for item in payload[key]["records"]}
    actual = {(ref["source"], ref["id"]) for row in catalog["records"] for ref in row["sources"]}
    assert refs == actual and len(catalog["records"]) < len(actual)
    assert all(row["pictures"] == picture_for(row, photos) and "description" not in row
               for row in catalog["records"])
    assert all(not row["pictures"] for feed in payload.values() for row in feed["records"])
    assert all(s["success"] == payload[s["id"]]["success"] for s in status["sources"])
    print(f"Public release verified: {len(files)} files, {len(actual)} official IDs, {len(catalog['records'])} records.")


if __name__ == "__main__":
    validate(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist")
