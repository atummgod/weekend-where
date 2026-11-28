"""Select and verify individually reviewed photos for the public catalog."""

import hashlib
import json
import re
from urllib.parse import urlsplit

from catalog import SOURCES, match_name

REGISTRY = "photo-registry.json"
ASSET = re.compile(r"assets/photos/[a-z0-9-]+-[a-f0-9]{12}-(?:480|960)\.jpg")
GOV_LICENSE = "https://data.gov.tw/licenses"
CC_LICENSE = re.compile(r"https://creativecommons\.org/(?:licenses/by(?:-sa)?/[234]\.\d|publicdomain/zero/1\.0)/")


def verified_photos(site):
    data = json.loads((site / REGISTRY).read_bytes())
    if data["version"] != 1 or not data["photos"]:
        raise ValueError("Unsupported photo registry")
    by_ref, assets, ids = {}, set(), set()
    for photo in data["photos"]:
        photo_id, method, refs = photo["id"], photo["method"], photo["refs"]
        if (photo_id in ids or not re.fullmatch(r"[a-z0-9-]+", photo_id) or not refs or
                photo["kind"] not in ("event", "spot") or not photo["city"] or
                not all(photo[key] for key in ("title", "caption", "author", "publisher", "license",
                                               "sourcePage", "rightsEvidence", "verifiedDate"))):
            raise ValueError("Missing photo provenance")
        page = urlsplit(photo["sourcePage"])
        if page.scheme != "https" or page.username or page.password:
            raise ValueError("Invalid photo source page")
        if method == "tourism-full":
            licensed = (page.hostname == "media.taiwan.net.tw" and "/portal/media/collection/" in page.path
                        and "完全授權" in photo["rightsEvidence"] and photo["licenseUrl"] == GOV_LICENSE)
        elif method == "commons":
            licensed = (page.hostname == "commons.wikimedia.org" and page.path.startswith("/wiki/File:")
                        and CC_LICENSE.fullmatch(photo["licenseUrl"]))
        else:
            licensed = False
        if not licensed:
            raise ValueError(f"Unapproved photo method: {photo_id}")
        for variant, max_width, max_bytes in (("thumb", 480, 125_000), ("large", 960, 350_000)):
            file = photo[variant]
            path = file["path"]
            if (not ASSET.fullmatch(path) or path in assets or not path.endswith(f"-{max_width}.jpg")
                    or path.split("-")[-2] != file["sha256"][:12]
                    or not 250 <= file["width"] <= max_width or not 140 <= file["height"] <= 850):
                raise ValueError("Invalid photo variant")
            asset = site / path
            binary = asset.read_bytes()
            if (asset.is_symlink() or len(binary) > max_bytes or not binary.startswith(b"\xff\xd8")
                    or b"Exif\0\0" in binary or b"http://ns.adobe.com/xap/" in binary
                    or hashlib.sha256(binary).hexdigest() != file["sha256"]):
                raise ValueError(f"Invalid image content: {photo_id}/{variant}")
            assets.add(path)
        ids.add(photo_id)
        for ref in refs:
            source, _, raw_id = ref.partition(":")
            if source not in SOURCES or not raw_id or ref in by_ref:
                raise ValueError(f"Duplicate or invalid photo reference: {ref}")
            by_ref[ref] = photo
    return by_ref, assets


def picture_for(item, registry):
    for source in item["sources"]:
        photo = registry.get(f'{source["source"]}:{source["id"]}')
        if (photo and item["kind"] == photo["kind"] and photo["city"] in item["cities"]
                and match_name(photo["title"]) == match_name(item["name"])):
            return [{key: photo[key] for key in ("id", "caption", "author", "publisher", "license",
                                                 "licenseUrl", "sourcePage", "thumb", "large")}]
    return []
