"""Build an allowlisted source archive; never copy runtime folders or print secrets."""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    "provider-token": re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-(?:proj-)?[A-Za-z0-9_-]{24,}|AIza[A-Za-z0-9_-]{30,}|AKIA[A-Z0-9]{16})"),
    "private-key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "steam-session": re.compile(r"(?i)(?:steamLoginSecure|sessionid)\s*[=:]\s*[\"']?[A-Za-z0-9%|]{20,}"),
    "credential-url": re.compile(r"(?i)[?&](?:token|key|api_key|access_token)=[A-Za-z0-9_%.-]{16,}"),
    "credential-assignment": re.compile(r'''(?i)\b(?:api_key|steam_api_key|backpack_token|password|access_token|client_secret)\s*[=:]\s*["'][A-Za-z0-9_./+\-=]{20,}["']'''),
    "personal-windows-path": re.compile(r"(?i)[A-Z]:[\\/]+Users[\\/]+[A-Za-z0-9_.-]+[\\/]"),
    "email-address": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
}
BLOCKED_PARTS = {".git", ".market-browser", ".cache", ".claude", ".codex", "__pycache__", "outputs"}
SECRET_NAMES = {"keys.dat", "secrets.toml", "cookies.json", "storage_state.json"}
README_SCREENSHOTS = {
    "docs/screenshots/inventar.png",
    "docs/screenshots/preisvergleich.png",
    "docs/screenshots/robo-teile.png",
}


def manifest_paths(root):
    names = json.loads((root / "release-files.json").read_text(encoding="utf-8"))
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError("Invalid release manifest")
    if len(set(names)) != len(names):
        raise ValueError("Duplicate release manifest path")
    result = []
    for name in names:
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name
                or any(p in BLOCKED_PARTS or p.startswith((".venv", ".env")) for p in path.parts)
                or path.name in SECRET_NAMES or name == "data/tf2_german.json"):
            raise ValueError("Forbidden release manifest path")
        file = root.joinpath(*path.parts)
        if any(parent.is_symlink() or getattr(parent, "is_junction", lambda: False)()
               for parent in (file, *file.parents) if parent != root and parent.is_relative_to(root)):
            raise ValueError("Release paths must not be links")
        if not file.is_file() or not file.resolve().is_relative_to(root.resolve()):
            raise ValueError("Missing or external release file")
        result.append((name, file))
    return result


def known_secrets(root):
    # Read the existing store only; never save, delete, log or return its values to CLI output.
    spec = importlib.util.spec_from_file_location("release_key_store", root / "secrets_store.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    values = list(module.load().values())
    values += [os.getenv(key, "") for key in (
        "BACKPACK_TF_TOKEN", "STEAM_WEB_API_KEY", "STEAM_API_KEY", "STN_API_KEY", "CRATE_API_KEY"
    )]
    return [v for v in values if isinstance(v, str) and len(v) >= 8]


def metadata_free_png(data):
    """Accept the RGB PNG layout used by the README captures, with no ancillary chunks."""
    signature = b"\x89PNG\r\n\x1a\n"
    if not data.startswith(signature):
        return False
    offset = len(signature)
    chunks = []
    while offset + 12 <= len(data):
        size = int.from_bytes(data[offset:offset + 4], "big")
        kind = data[offset + 4:offset + 8]
        end = offset + size + 12
        if kind not in (b"IHDR", b"IDAT", b"IEND") or end > len(data):
            return False
        if zlib.crc32(data[offset + 4:end - 4]) != int.from_bytes(data[end - 4:end], "big"):
            return False
        if (kind == b"IHDR" and size != 13) or (kind == b"IEND" and size != 0):
            return False
        chunks.append(kind)
        offset = end
    return (offset == len(data) and len(chunks) >= 3 and chunks[0] == b"IHDR"
            and chunks[-1] == b"IEND" and all(kind == b"IDAT" for kind in chunks[1:-1]))


def scan(files, secrets=()):
    findings = []
    for name, file in files:
        raw = file.read_bytes()
        for secret in secrets:
            if secret.encode("utf-8") in raw:
                findings.append((name, 0, "locally-stored-secret"))
        if name in README_SCREENSHOTS:
            if not metadata_free_png(raw):
                findings.append((name, 0, "invalid-screenshot-or-png-metadata"))
            continue
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            findings.append((name, 0, "non-text-file"))
            continue
        for line_no, line in enumerate(text.splitlines(), 1):
            for kind, pattern in PATTERNS.items():
                if pattern.search(line):
                    findings.append((name, line_no, kind))
        if name.endswith(".py"):
            # Catch bare hex API keys; the three reviewed 64-char icon cache hashes
            # in desk_ui.py are file identifiers. The repeated test key is synthetic.
            for node in ast.walk(ast.parse(text, filename=name)):
                if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                    continue
                value = node.value
                if re.fullmatch(r"[a-fA-F0-9]{32,64}", value):
                    if name == "desk_ui.py" and len(value) == 64:
                        continue
                    if name == "test_inventory.py" and value == "0123456789ABCDEF" * 2:
                        continue
                    findings.append((name, node.lineno, "hex-secret-candidate"))
    return sorted(set(findings))


def tracked_extras(root, allowed):
    if not (root / ".git").exists():
        return []
    try:
        result = subprocess.run(["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        raise ValueError("Git index could not be checked") from None
    return [n for n in result.stdout.decode("utf-8").split("\0") if n and n not in allowed | {"SHA256SUMS"}]


def checksum_text(contents, *, normalize_newlines=False):
    lines = []
    for name, data in contents.items():
        if normalize_newlines and name not in README_SCREENSHOTS:
            data = data.replace(b"\r\n", b"\n")
        lines.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
    return "".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="Check the manifest, Git index and checksums without writing")
    action.add_argument("--refresh-checksums", action="store_true", help="Regenerate the source SHA256SUMS")
    action.add_argument("--output", type=Path, help="New ZIP path outside the source directory")
    args = parser.parse_args(argv)
    try:
        files = manifest_paths(ROOT)
        secrets = known_secrets(ROOT)
        findings = scan(files, secrets)
        extras = tracked_extras(ROOT, {name for name, _ in files})
        for name in extras:
            findings.append((name, 0, "unreviewed-git-file"))
        if findings:
            for name, line, kind in findings:
                print(f"BLOCKED: {name}:{line}: {kind}", file=sys.stderr)
            return 1
        contents = {name: file.read_bytes() for name, file in files}
        checksums = checksum_text(contents)
        if args.check or args.refresh_checksums:
            checksum_file = ROOT / "SHA256SUMS"
            if checksum_file.is_symlink() or getattr(checksum_file, "is_junction", lambda: False)():
                raise ValueError("Checksum file must not be a link")
            # Source checkouts can have CRLF. A ZIP carries exact-byte hashes for its own files.
            source_checksums = checksum_text(contents, normalize_newlines=True)
            if args.refresh_checksums:
                checksum_file.write_text(source_checksums, encoding="utf-8", newline="\n")
                print(f"Updated SHA256SUMS for {len(files)} source files.")
            elif (not checksum_file.is_file()
                  or checksum_file.read_text(encoding="utf-8") not in (checksums, source_checksums)):
                print("SHA256SUMS is stale. Run python tools/prepare_release.py --refresh-checksums.", file=sys.stderr)
                return 1
            else:
                print(f"Checked {len(files)} source files and checksums; {len(secrets)} local secret values compared; no findings.")
            return 0
        output = args.output.resolve()
        if output.is_relative_to(ROOT) or output.suffix.lower() != ".zip":
            raise ValueError("Use a ZIP destination outside the source directory")
        # Snapshot exactly the bytes just scanned; scan again before creating an exclusive ZIP.
        import tempfile
        with tempfile.TemporaryDirectory(prefix="tf2-release-check-") as temporary:
            snapshots = []
            for name, data in contents.items():
                file = Path(temporary).joinpath(*PurePosixPath(name).parts)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
                snapshots.append((name, file))
            if scan(snapshots, secrets):
                raise ValueError("Source changed during validation; run again")
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as archive:
            for name, data in contents.items():
                archive.writestr(name, data)
            archive.writestr("SHA256SUMS", checksums)
        print(f"Created source ZIP with {len(contents)} reviewed files plus SHA256SUMS.")
        return 0
    except (OSError, ValueError, SyntaxError) as error:
        # Keep OS and parser exception strings out of logs: they may include user paths/content.
        print(f"Release failed ({type(error).__name__}); check manifest, destination and permissions.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
