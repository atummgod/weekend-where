"""Read nearby Wikimedia Commons candidate metadata for manual review."""

import argparse
import html
import json
import re
import shutil
import subprocess
from urllib.parse import urlencode

from catalog import km, match_name
from photos import CC_LICENSE

ENDPOINT = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "WeekendWhere/1.0.1 (https://github.com/atummgod/weekend-where)"
METADATA = "Artist|ImageDescription|LicenseShortName|LicenseUrl|GPSLatitude|GPSLongitude|Restrictions"


def plain(value):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value)).split())


def candidates(name, point, aliases, radius):
    parameters = {
        "action": "query", "format": "json", "formatversion": 2, "generator": "geosearch",
        "ggsnamespace": 6, "ggscoord": "|".join(map(str, point)), "ggsradius": radius,
        "ggslimit": 45, "prop": "imageinfo|coordinates", "iiprop": "url|mime|extmetadata",
        "iiextmetadatafilter": METADATA,
    }
    curl = shutil.which("curl")
    if not curl:
        raise RuntimeError("curl is required")
    payload = json.loads(subprocess.check_output([
        curl, "-fsS", "--max-time", "20", "-A", USER_AGENT, ENDPOINT + "?" + urlencode(parameters)
    ]))
    if "error" in payload:
        raise RuntimeError("Wikimedia query failed")
    labels = [match_name(label) for label in [name, *aliases]]
    results = []
    for page in payload.get("query", {}).get("pages", []):
        images = page.get("imageinfo", [])
        if not images or images[0].get("mime") not in {"image/jpeg", "image/png"}:
            continue
        image = images[0]
        metadata = {key: plain(value["value"]) for key, value in image["extmetadata"].items()}
        license_url = metadata.get("LicenseUrl", "").replace("http://creativecommons.org", "https://creativecommons.org")
        license_url = license_url.rstrip("/") + "/"
        if not CC_LICENSE.fullmatch(license_url) or metadata.get("Restrictions") or not metadata.get("Artist"):
            continue
        title, description = page["title"], metadata.get("ImageDescription", "")
        identity = match_name(title + description)
        if not any(label and label in identity for label in labels):
            continue
        coords = page.get("coordinates") or []
        if coords:
            camera = (coords[0]["lat"], coords[0]["lon"])
        else:
            try:
                camera = (float(metadata["GPSLatitude"]), float(metadata["GPSLongitude"]))
            except (KeyError, ValueError):
                continue
        distance = round(km(point, camera) * 1000)
        if distance <= radius:
            results.append({"title": title, "author": metadata["Artist"], "license": metadata["LicenseShortName"],
                            "licenseUrl": license_url, "sourcePage": image["descriptionurl"],
                            "distanceMeters": distance, "description": description[:400]})
    return sorted(results, key=lambda item: item["distanceMeters"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("lat", type=float)
    parser.add_argument("lon", type=float)
    parser.add_argument("--alias", action="append", default=[])
    parser.add_argument("--radius", type=int, choices=range(100, 1501), metavar="100–1500", default=600)
    args = parser.parse_args()
    if not -90 <= args.lat <= 90 or not -180 <= args.lon <= 180:
        parser.error("expected a public attraction's latitude and longitude")
    print(json.dumps(candidates(args.name, (args.lat, args.lon), args.alias, args.radius), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
