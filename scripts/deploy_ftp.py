#!/usr/bin/env python3
"""Publish a built static site, backing up every remote file before replacing it."""

import argparse
from datetime import datetime, timezone
from ftplib import FTP, FTP_TLS, error_perm
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import ssl
import sys
import uuid


ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_NAMES = {
    "server.md", "terminal_proxy.txt", "gemfile", "gemfile.lock", "package.json",
    "package-lock.json", "readme.md", "license", "agents.md",
    "run_server.sh", "_config.yml", "manifest.json",
}
FORBIDDEN_SUFFIXES = {".py", ".pyc", ".rb", ".sh", ".ps1", ".bat", ".cmd", ".yml", ".yaml", ".md", ".pem", ".key"}


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def safe_relative(name):
    """Reject absolute paths, traversal, Windows paths and hidden/source files."""
    path = PurePosixPath(name)
    if not name or path.is_absolute() or "\\" in name or ":" in name or any(ord(char) < 32 for char in name):
        raise ValueError("Invalid publication path")
    if any(part in {"", ".", ".."} or part.startswith((".", "_")) for part in name.split("/")):
        raise ValueError("Hidden files and source directories cannot be published")
    if path.name.lower() in FORBIDDEN_NAMES or path.suffix.lower() in FORBIDDEN_SUFFIXES:
        raise ValueError("Source or private file cannot be published: " + name)
    return path


def site_files(site):
    if any(path.is_symlink() for path in [site, *site.parents]) or not site.is_dir():
        raise ValueError("Site must be an existing, non-symlink directory")
    if not (site / "index.html").is_file():
        raise ValueError("Site must contain index.html")
    files = []
    for path in site.rglob("*"):
        if path.is_symlink():
            raise ValueError("Symlinks cannot be published")
        relative = path.relative_to(site).as_posix()
        safe_relative(relative)
        if path.is_file():
            files.append(relative)
    return sorted(files, key=lambda name: (name == "index.html", name))


def read_config(path):
    config = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and ":" in line:
                key, value = line.split(":", 1)
                config[key.strip().lower()] = value.strip()
    for key in ("protocol", "host", "port", "username", "password", "directory", "encoding"):
        if "FTP_" + key.upper() in os.environ:
            config[key] = os.environ["FTP_" + key.upper()]
    config.setdefault("protocol", "ftp")
    config.setdefault("port", "21")
    config.setdefault("encoding", "gb18030")
    for key in ("host", "username", "password", "directory"):
        if not config.get(key):
            raise ValueError("Missing FTP setting: " + key)
    if config["protocol"] not in {"ftp", "ftps"}:
        raise ValueError("FTP protocol must be ftp or ftps")
    directory = PurePosixPath(config["directory"])
    if not directory.is_absolute() or str(directory) == "/" or ".." in directory.parts or "\\" in str(directory):
        raise ValueError("FTP directory must be an absolute, non-root publication directory")
    config["directory"] = str(directory)
    config["port"] = int(config["port"])
    if not 1 <= config["port"] <= 65535:
        raise ValueError("Invalid FTP port")
    return config


def connect(config):
    if config["protocol"] == "ftps":
        ftp = FTP_TLS(timeout=30, encoding=config["encoding"], context=ssl.create_default_context())
    else:
        ftp = FTP(timeout=30, encoding=config["encoding"])
    try:
        ftp.connect(config["host"], config["port"])
        ftp.login(config["username"], config["password"])
        if config["protocol"] == "ftps":
            ftp.prot_p()
        ftp.cwd(config["directory"])
        return ftp
    except Exception:
        ftp.close()
        raise


def remote_names(ftp):
    try:
        return {name for name, facts in ftp.mlsd() if facts.get("type") not in {"cdir", "pdir"}}
    except error_perm as error:
        if str(error)[:3] not in {"500", "501", "502", "504"}:
            raise
    return {PurePosixPath(name.rstrip("/")).name for name in ftp.nlst()} - {".", ".."}


def remote_exists(ftp, directory, name):
    """Use directory listings so a permission failure never means 'not found'."""
    ftp.cwd(directory)
    parts = PurePosixPath(name).parts
    for parent in parts[:-1]:
        if parent not in remote_names(ftp):
            return False
        ftp.cwd(parent)
    return parts[-1] in remote_names(ftp)


def identity(config):
    return {key: config[key] for key in ("protocol", "host", "port", "username", "directory")}


def backup(ftp, config, names, backup_root):
    """Complete every backup before permitting any remote mutation."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    destination = backup_root / stamp
    destination.mkdir(parents=True, exist_ok=False)
    manifest = {"version": 1, "status": "incomplete", "server": identity(config), "files": [], "new_files": []}
    manifest_path = destination / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for name in names:
        safe_relative(name)
        if not remote_exists(ftp, config["directory"], name):
            manifest["new_files"].append(name)
            continue
        local = destination / "files" / name
        local.parent.mkdir(parents=True, exist_ok=True)
        with local.open("wb") as output:
            ftp.retrbinary("RETR " + PurePosixPath(name).name, output.write)
        manifest["files"].append({"path": name, "size": local.stat().st_size, "sha256": digest(local)})
    manifest["status"] = "ready"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ftp.cwd(config["directory"])
    return destination


def ensure_parent(ftp, directory, name):
    ftp.cwd(directory)
    for parent in PurePosixPath(name).parts[:-1]:
        if parent not in remote_names(ftp):
            ftp.mkd(parent)
        ftp.cwd(parent)


def upload_files(ftp, config, source, names):
    for name in sorted(names, key=lambda item: (item == "index.html", item)):
        safe_relative(name)
        local = source / name
        ensure_parent(ftp, config["directory"], name)
        filename = PurePosixPath(name).name
        temporary = ".codex-upload-" + uuid.uuid4().hex + ".tmp"
        try:
            with local.open("rb") as data:
                ftp.storbinary("STOR " + temporary, data)
            downloaded = hashlib.sha256()
            ftp.retrbinary("RETR " + temporary, downloaded.update)
            if downloaded.hexdigest() != digest(local):
                raise RuntimeError("Uploaded file verification failed: " + name)
            ftp.rename(temporary, filename)
        except Exception:
            try:
                ftp.delete(temporary)
            except Exception:
                pass
            raise
        print("Published " + name)
    ftp.cwd(config["directory"])


def restore_files(directory, config):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("version") != 1 or manifest.get("status") != "ready":
        raise ValueError("Backup is incomplete or unsupported")
    if manifest.get("server") != identity(config):
        raise ValueError("Backup belongs to a different FTP destination")
    names = []
    for entry in manifest["files"]:
        name = entry["path"]
        safe_relative(name)
        path = directory / "files" / name
        if any(parent.is_symlink() for parent in [path, *path.parents]) or not path.is_file():
            raise ValueError("Backup file missing or unsafe")
        if path.stat().st_size != entry["size"] or digest(path) != entry["sha256"]:
            raise ValueError("Backup file verification failed: " + name)
        names.append(name)
    return names


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=ROOT / "_site" / "ustc")
    parser.add_argument("--config", type=Path, default=ROOT / "server.md")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Validate and list local files; no connection needed")
    mode.add_argument("--check", action="store_true", help="Log in and list publication directory; no writes")
    mode.add_argument("--restore", type=Path, help="Restore backed-up files, retaining other remote files")
    args = parser.parse_args(argv)
    config = {}
    ftp = None
    try:
        if args.dry_run:
            names = site_files(args.site)
            print("Validated {} files (no connection or upload):".format(len(names)))
            print("\n".join(names))
            return 0
        config = read_config(args.config)
        if args.check:
            ftp = connect(config)
            print("FTP login succeeded; publication directory: " + config["directory"])
            print("\n".join(sorted(remote_names(ftp))))
            return 0
        source = args.restore / "files" if args.restore else args.site
        names = restore_files(args.restore, config) if args.restore else site_files(source)
        ftp = connect(config)
        saved = backup(ftp, config, names, ROOT / ".deploy-backups")
        print("Backup saved: " + str(saved))
        upload_files(ftp, config, source, names)
        print("Published {} files. Other remote files were retained.".format(len(names)))
        return 0
    except Exception as error:
        message = str(error)
        if config.get("password"):
            message = message.replace(config["password"], "[redacted]")
        print("Publish failed ({}): {}".format(type(error).__name__, message), file=sys.stderr)
        return 1
    finally:
        if ftp is not None:
            ftp.close()


if __name__ == "__main__":
    sys.exit(main())
