"""Convert a pip dry-run report into a platform-specific candidate inventory."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOTS = {"flask", "waitress", "mutagen", "spotdl"}


def inventory(report: dict, expected_spotdl: str = "4.5.2") -> tuple[str, list[dict]]:
    if report.get("version") != "1" or not isinstance(report.get("install"), list):
        raise ValueError("Unsupported pip installation report")
    packages = {}
    for item in report["install"]:
        meta = item["metadata"]
        name = re.sub(r"[-_.]+", "-", meta["name"]).lower()
        version = meta["version"]
        info = item["download_info"]
        url = urlsplit(info["url"])
        digest = info.get("archive_info", {}).get("hashes", {}).get("sha256", "")
        if (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
                or not re.fullmatch(r"[A-Za-z0-9.!+_-]+", version)
                or name in packages or item.get("is_direct") or item.get("is_yanked")
                or url.scheme != "https" or url.netloc != "files.pythonhosted.org"
                or not url.path.endswith(".whl") or url.query or url.fragment
                or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise ValueError(f"Unacceptable or duplicate artifact: {name}")
        packages[name] = {"name": name, "version": version, "sha256": digest,
                          "url": info["url"], "requested": bool(item.get("requested")),
                          "license_expression": meta.get("license_expression"),
                          "license": meta.get("license"),
                          "license_classifiers": [x for x in meta.get("classifier", []) if x.startswith("License ::")],
                          "requires_dist": meta.get("requires_dist", [])}
    if not ROOTS <= {name for name, pkg in packages.items() if pkg["requested"]} or packages["spotdl"]["version"] != expected_spotdl:
        raise ValueError("Missing production roots or unexpected spotDL pin")
    ordered = [packages[name] for name in sorted(packages)]
    lock = "".join(f'{pkg["name"]}=={pkg["version"]} --hash=sha256:{pkg["sha256"]}\n' for pkg in ordered)
    return lock, ordered


def main() -> None:
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2])
    expected_spotdl = sys.argv[3] if len(sys.argv) > 3 else "4.5.2"
    lock, packages = inventory(report, expected_spotdl)
    out.mkdir(parents=True, exist_ok=True)
    (out / "candidate-requirements.txt").write_text(lock, encoding="utf-8")
    (out / "inventory.json").write_text(json.dumps({"environment": report.get("environment"), "pip_version": report.get("pip_version"), "packages": packages}, indent=2) + "\n", encoding="utf-8")
    print(f"CANDIDATE_PACKAGES={len(packages)}")
    print(lock, end="")


if __name__ == "__main__":
    main()
