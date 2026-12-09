"""Inventory actual installed wheel licenses; never infer a notice from metadata alone."""
from email.parser import BytesParser
import hashlib
import json
from pathlib import Path
import re
import sys


def inventory(site, report):
    def canonical(name):
        return re.sub(r"[-_.]+", "-", name).lower()

    expected = {canonical(item["metadata"]["name"]): item["metadata"]["version"]
                for item in report["install"]}
    found = {}
    for directory in sorted(site.glob("*.dist-info")):
        # Wheel directory versions are normalized (e.g. 2026.12.06 ->
        # 2026.12.6); compare the actual installed METADATA to pip's report.
        metadata = BytesParser().parsebytes((directory / "METADATA").read_bytes())
        names = metadata.get_all("Name", [])
        versions = metadata.get_all("Version", [])
        if len(names) != 1 or len(versions) != 1:
            raise ValueError(f"Invalid installed metadata: {directory.name}")
        name, version = canonical(names[0]), versions[0]
        directory_name, _ = directory.name.removesuffix(".dist-info").rsplit("-", 1)
        if canonical(directory_name) != name or name in found or expected.get(name) != version:
            raise ValueError(f"Unexpected installed distribution: {directory.name}")
        notices = []
        for file in sorted(directory.rglob("*")):
            if file.is_file() and file.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                data = file.read_bytes()
                if data.strip():
                    notices.append({"path": file.relative_to(site).as_posix(),
                                    "sha256": hashlib.sha256(data).hexdigest()})
        if not notices:
            raise ValueError(f"No installed license notice: {directory.name}")
        found[name] = {"version": version, "notices": notices}
    if found.keys() != expected.keys():
        raise ValueError(f"Missing installed distributions: {expected.keys() - found.keys()}")
    return found


if __name__ == "__main__":
    site, report, output = map(Path, sys.argv[1:])
    result = inventory(site, json.loads(report.read_text(encoding="utf-8-sig")))
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"PASS: installed license notices for {len(result)} wheels")
