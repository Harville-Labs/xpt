import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_every_package_has_the_version_that_the_release_tag_names():
    crate = tomllib.loads((ROOT / "rust/Cargo.toml").read_text())
    locked = tomllib.loads((ROOT / "rust/Cargo.lock").read_text())
    versions = {
        "rust/Cargo.toml": crate["package"]["version"],
        "rust/Cargo.lock": next(p["version"] for p in locked["package"] if p["name"] == "xpt"),
        "js/package.json": json.loads((ROOT / "js/package.json").read_text())["version"],
    }
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert versions == dict.fromkeys(versions, version)
