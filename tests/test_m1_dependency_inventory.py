"""Synthetic pip report validation; no network or third-party imports."""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.dependency_inventory import inventory


def fixture():
    return {"version": "1", "install": [
        {"metadata": {"name": name, "version": version}, "requested": True,
         "is_direct": False, "is_yanked": False,
         "download_info": {"url": f"https://files.pythonhosted.org/packages/{name}.whl", "archive_info": {"hashes": {"sha256": "a" * 64}}}}
        for name, version in [("Flask", "3.1.3"), ("Waitress", "3.0.2"), ("Mutagen", "1.47.0"), ("spotDL", "4.5.2")]]}


def main():
    report = fixture()
    lock, packages = inventory(report)
    assert len(packages) == 4 and lock.startswith("flask==3.1.3 --hash=sha256:")
    assert packages[0]["license_expression"] is None
    for change in (lambda r: r.update(version="2"),
                   lambda r: r["install"].pop(),
                   lambda r: r["install"].append(copy.deepcopy(r["install"][0])),
                   lambda r: r["install"][0].update(is_direct=True),
                   lambda r: r["install"][0].update(is_yanked=True),
                   lambda r: r["install"][0]["download_info"].update(url="https://files.pythonhosted.org.evil.invalid/a.whl"),
                   lambda r: r["install"][0]["download_info"].update(url="https://files.pythonhosted.org/a.tar.gz"),
                   lambda r: r["install"][0]["download_info"].update(archive_info={}),
                   lambda r: r["install"][-1]["metadata"].update(version="4.6.0")):
        broken = copy.deepcopy(report)
        change(broken)
        try:
            inventory(broken)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid candidate accepted")
    alternate = fixture()
    alternate["install"][-1]["metadata"]["version"] = "4.6.0"
    assert inventory(alternate, "4.6.0")[1][-2]["version"] == "4.6.0"
    print("PASS: candidate dependency report validation, wheel provenance, hash and explicit candidate pin")


if __name__ == "__main__":
    main()
