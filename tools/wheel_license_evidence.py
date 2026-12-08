"""Collect license evidence from exact downloaded wheels; not license clearance."""
from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

LICENSE_NAME = re.compile(r"^(licen[cs]e|copying|copyright|notice|authors)(?:[._-].*|$)", re.I)
MAX_LICENSE_BYTES = 8 * 1024 * 1024


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def collect(inventory: dict, wheels: Path, output: Path) -> list[dict]:
    output.mkdir(parents=True, exist_ok=True)
    evidence = []
    seen = set()
    for pkg in inventory["packages"]:
        name = pkg["name"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or name in seen:
            raise ValueError(f"Invalid or duplicate package: {name}")
        seen.add(name)
        filename = unquote(urlsplit(pkg["url"]).path.rsplit("/", 1)[-1])
        if not filename.endswith(".whl") or "/" in filename or "\\" in filename or ":" in filename:
            raise ValueError(f"Invalid wheel filename: {filename}")
        wheel = wheels / filename
        if digest(wheel) != pkg["sha256"]:
            raise ValueError(f"Wheel hash mismatch: {name}")
        files = []
        with zipfile.ZipFile(wheel) as archive:
            for info in sorted(archive.infolist(), key=lambda entry: entry.filename):
                path = PurePosixPath(info.filename)
                in_license_dir = any(part.endswith(".dist-info") and i + 1 < len(path.parts)
                                     and path.parts[i + 1] == "licenses"
                                     for i, part in enumerate(path.parts))
                if info.is_dir() or not (in_license_dir or LICENSE_NAME.match(path.name)):
                    continue
                if info.file_size > MAX_LICENSE_BYTES:
                    raise ValueError(f"Oversized license evidence: {name}: {info.filename}")
                content = archive.read(info)
                # Never extract an archive-controlled path. Preserve the member name in the inventory.
                relative = Path("wheel-licenses") / name / f"{len(files):04d}.txt"
                destination = output / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
                files.append({"member": info.filename, "evidence": relative.as_posix(),
                              "sha256": hashlib.sha256(content).hexdigest(),
                              "size": len(content)})
        evidence.append({"name": name, "version": pkg["version"], "wheel": filename,
                         "wheel_sha256": pkg["sha256"], "license_expression": pkg.get("license_expression"),
                         "license_classifiers": pkg.get("license_classifiers", []),
                         "files": files, "review_required": True})
    (output / "wheel-license-inventory.json").write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"LICENSE_EVIDENCE_PACKAGES={len(evidence)}")
    print("NO_LICENSE_FILE=" + ",".join(p["name"] for p in evidence if not p["files"]))
    return evidence


if __name__ == "__main__":
    collect(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")),
            Path(sys.argv[2]), Path(sys.argv[3]))
