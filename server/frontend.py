"""Resolve public files for the product and admin frontends."""
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {"product": "web", "admin": "web-admin"}
VERSION = re.compile(r"[0-9a-f]{64}")


def static_file(path):
    app = "admin" if path.startswith("/admin/") else "product"
    prefix = "/admin/" if app == "admin" else "/"
    name = path.removeprefix(prefix) or "index.html"
    if any(not part or part.startswith(".") or "\\" in part for part in name.split("/")):
        return None
    if name == "favicon.svg" and app == "product":
        name = "shared/favicon.svg"

    store = os.environ.get("DAOLOOK_FRONTEND_RELEASE_ROOT")
    if store:
        releases = (Path(store) / app / "releases").resolve()
        if name.startswith("releases/"):
            version, _, name = name.removeprefix("releases/").partition("/")
            if not VERSION.fullmatch(version) or not name:
                return None
            directory = releases / version
        else:
            directory = (releases.parent / "current").resolve()
        if directory.parent != releases or not VERSION.fullmatch(directory.name):
            return None
    elif name.startswith("shared/"):
        directory, name = ROOT / "web-shared", name.removeprefix("shared/")
    else:
        directory = ROOT / SOURCES[app]
    target = (directory / name).resolve()
    return target if target.is_relative_to(directory) and target.is_file() else None
