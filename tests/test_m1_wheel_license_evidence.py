"""Offline synthetic wheel-license evidence tests."""
import hashlib
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.wheel_license_evidence import collect, digest


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    wheels = root / "wheels"
    wheels.mkdir()
    wheel = wheels / "fixture-1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("fixture-1.0.dist-info/licenses/LICENSE", "fixture license")
        archive.writestr("../NOTICE", "fixture notice")
        archive.writestr("fixture/main.py", "not a license")
    missing = wheels / "missing-1.0-py3-none-any.whl"
    with zipfile.ZipFile(missing, "w") as archive:
        archive.writestr("missing/main.py", "no license")
    def package(name, path):
        return {"name": name, "version": "1.0",
                "url": "https://files.pythonhosted.org/packages/" + path.name,
                "sha256": digest(path)}
    inventory = {"packages": [package("fixture", wheel), package("missing", missing)]}
    output = root / "out"
    result = collect(inventory, wheels, output)
    assert len(result[0]["files"]) == 2 and result[1]["files"] == []
    assert all(p["review_required"] for p in result)
    for entry in result[0]["files"]:
        path = output / entry["evidence"]
        assert path.is_file() and path.is_relative_to(output)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]
    assert not (root / "NOTICE").exists() and not (output / "NOTICE").exists()
    inventory["packages"][0]["sha256"] = "0" * 64
    try:
        collect(inventory, wheels, output)
    except ValueError as exc:
        assert "hash mismatch" in str(exc)
    else:
        raise AssertionError("Mismatched wheel accepted")
print("PASS: exact wheel license evidence, missing files, safe paths and hash rejection")
