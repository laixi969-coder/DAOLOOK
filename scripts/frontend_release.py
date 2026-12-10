"""Build immutable frontend releases and independently switch either entry point."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.frontend import ROOT, SOURCES, VERSION


def build(app, store, source=ROOT):
    prefix = "/admin/" if app == "admin" else "/"
    files = {}
    for directory, namespace in [(source / SOURCES[app], ""), (source / "web-shared", "shared/")]:
        for path in sorted(directory.rglob("*")):
            if path.is_file() and all(not p.startswith(".") for p in path.relative_to(directory).parts):
                files[namespace + path.relative_to(directory).as_posix()] = path.read_bytes()
    if "index.html" not in files:
        raise ValueError(f"Missing entry point for {app}")
    # Bump the format version if the generated representation changes.
    digest = hashlib.sha256(f"daolook-frontend-v1/{app}".encode())
    for name, data in sorted(files.items()):
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    version = digest.hexdigest()

    def pin(match):
        attr, url = match.groups()
        asset = url.removeprefix(prefix)
        if not asset:
            return match[0]
        if not url.startswith(prefix) or asset not in files:
            raise ValueError(f"Missing {app} asset {url}")
        return f'{attr}="{prefix}releases/{version}/{asset}"'

    releases = store / app / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=releases) as tmp:
        stage = Path(tmp) / version
        stage.mkdir()
        for name, data in files.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if name.endswith(".html"):
                data = re.sub(r'(src|href)="(/[^"]*)"', pin, data.decode()).encode()
            target.write_bytes(data)
        (stage / "version.json").write_text(json.dumps({"app": app, "version": version}) + "\n")
        # Another builder may already have installed this exact version.
        with (releases.parent / ".publish.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not (releases / version).exists():
                stage.rename(releases / version)
    return version


def activate(app, store, version):
    if not VERSION.fullmatch(version):
        raise ValueError("Invalid release version")
    app_root = store / app
    release = Path("releases") / version
    manifest = app_root / release / "version.json"
    if not manifest.is_file() or json.loads(manifest.read_bytes()) != {"app": app, "version": version}:
        raise ValueError(f"Missing {app} release {version}")
    with tempfile.TemporaryDirectory(dir=app_root) as tmp:
        link = Path(tmp) / "current"
        link.symlink_to(release)
        os.replace(link, app_root / "current")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "activate", "publish"))
    parser.add_argument("app", choices=SOURCES)
    parser.add_argument("--root", type=Path, required=True, help="Frontend release store")
    parser.add_argument("--version", help="Existing release to activate")
    args = parser.parse_args()
    if (args.command == "activate") != bool(args.version):
        parser.error("--version is required only for activate")
    version = args.version or build(args.app, args.root)
    if args.command != "build":
        activate(args.app, args.root, version)
    print(version)


if __name__ == "__main__":
    main()
