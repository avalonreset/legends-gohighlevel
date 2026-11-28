"""Offline release checks for links, private residue, EDR hygiene, and required artifacts."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "dist", "build", "__pycache__", ".github-audit", ".integration"}
REQUIRED = [
    ".legends-module",
    ".legends-router-pin",
    "README.md",
    "LICENSE",
    "NOTICE",
    "THIRD_PARTY_NOTICES.md",
    "CITATION.cff",
    "AGENTS.md",
    "SECURITY.md",
    "SUPPORT.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "CHANGELOG.md",
    "MANIFEST.in",
    "pyproject.toml",
    "setup.py",
    "routes.json",
    "wiki/index.md",
    "references/sources.md",
    "docs/AGENT-RECIPE.md",
    "docs/EMPIRE.md",
    "docs/RELEASE-READINESS.md",
    "docs/router-provenance.json",
    "docs/catalog-entry.candidate.json",
    "skills/cto-legends/SKILL.md",
    "knowledge/gohighlevel/pack.json",
    "knowledge/gohighlevel/vault/index.md",
    "assets/manifest.json",
    "assets/banner.png",
    "assets/banner.webp",
    "assets/preview.png",
    "assets/social-preview.png",
    "scripts/smoke_installed_resources.py",
    "scripts/verify_knowledge_attachment.py",
    ".github/workflows/checks.yml",
]
TEXT_SUFFIXES = {".md", ".py", ".json", ".toml", ".yml", ".in", ".txt", ".cfg", ".ini", ".cff", ".svg"}
FORBIDDEN = [
    r"(?i)[a-z]:\\users\\",
    r"(?i)\.tail[a-z0-9]+\.ts\.net",
    r"(?i)sk_live_[a-z0-9]{12,}",
    r"(?i)rk_live_[a-z0-9]{12,}",
    r"gh[pousr]_[A-Za-z0-9]{20,}",
    r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----",
    r"CREATE_NO_WINDOW",
    r"0x08000000",
    r"(?i)-WindowStyle\s+Hidden",
    r"(?i)-ExecutionPolicy\s+Bypass",
    r"ctypes\.windll",
    r"(?i)CryptUnprotectData",
    r"(?i)GetAsyncKeyState",
    r"(?i)windowsHide\s*:\s*true",
    r"(?i)(?:[ce]:[\\/](?:users|empire|legends-)|ctolegends\.com)",
    r"\b(?!12-3456789\b|00-0000000\b)\d{2}-\d{7}\b",
    r"(?i)[a-z0-9._%+-]+@gmail\.com",
    r"\bEAA(?!QplTDtestsecret)[A-Za-z0-9]{20,}\b",
    r"\bpit-(?!1234567890abcdef|abcdef1234567890|us-valid-token-999999|us-test-1234-5678-abcdef123456|valid-token-value-12345)[A-Za-z0-9_-]{16,}\b",
    r"(?i)(?:hubpro|rankyrank|glitchyglitch)",
]
FORBIDDEN_FILES = {".pem", ".key", ".p12", ".pfx", ".ps1", ".bat", ".cmd", ".vbs", ".ahk", ".ttf", ".otf"}
PNG_METADATA_CHUNKS = {"tEXt", "iTXt", "zTXt", "eXIf"}
WEBP_METADATA_CHUNKS = {b"EXIF", b"XMP "}
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def image_metadata_issues(path: Path) -> list[str]:
    """Flag raster metadata chunks that can carry authoring residue."""
    try:
        raw = path.read_bytes()
    except OSError:
        return [f"Cannot read image: {path}"]
    issues: list[str] = []
    suffix = path.suffix.lower()
    if suffix == ".png":
        if raw[:8] != b"\x89PNG\r\n\x1a\n":
            return [f"Not a PNG file: {path}"]
        offset = 8
        while offset + 8 <= len(raw):
            length = struct.unpack(">I", raw[offset : offset + 4])[0]
            chunk = raw[offset + 4 : offset + 8]
            try:
                name = chunk.decode("latin1")
            except UnicodeError:
                break
            if name in PNG_METADATA_CHUNKS:
                issues.append(f"Image metadata chunk {name} in {path.name}; strip authoring residue.")
            if name == "IEND":
                break
            offset += 12 + length
    elif suffix == ".webp":
        if raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
            return [f"Not a WebP file: {path}"]
        offset = 12
        while offset + 8 <= len(raw):
            tag = raw[offset : offset + 4]
            length = struct.unpack("<I", raw[offset + 4 : offset + 8])[0]
            if tag in WEBP_METADATA_CHUNKS:
                issues.append(f"Image metadata chunk {tag!r} in {path.name}; strip authoring residue.")
                break
            offset += 8 + length + (length % 2)
    return issues


def check(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for name in REQUIRED:
        if not (root / name).is_file():
            errors.append(f"Missing required file: {name}")

    skills_dir = root / "skills"
    if skills_dir.is_dir():
        skill_files = [
            p.relative_to(skills_dir).as_posix()
            for p in skills_dir.rglob("*")
            if p.is_file()
        ]
        if skill_files != ["cto-legends/SKILL.md"]:
            errors.append(f"One-skill rule violation under skills/: {skill_files}")

    manifest = root / "assets" / "manifest.json"
    if manifest.is_file():
        try:
            entries = json.loads(manifest.read_text(encoding="utf-8-sig"))["files"]
        except (ValueError, KeyError):
            errors.append("assets/manifest.json is not a manifest with files.")
            entries = []
        for entry in entries:
            target = root / "assets" / entry.get("name", "")
            try:
                raw = target.read_bytes()
            except OSError:
                errors.append(f"Manifest asset missing: {entry.get('name')}")
                continue
            if len(raw) != entry.get("bytes"):
                errors.append(f"Manifest byte mismatch: {entry.get('name')}")
            if hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
                errors.append(f"Manifest hash mismatch: {entry.get('name')}")

    router = root / "skills" / "cto-legends" / "SKILL.md"
    prov_path = root / "docs" / "router-provenance.json"
    if router.is_file() and prov_path.is_file():
        expected = json.loads(prov_path.read_text(encoding="utf-8-sig"))["sha256"]
        if hashlib.sha256(router.read_bytes()).hexdigest() != expected:
            errors.append("Router differs from its recorded canonical source.")

    init_path = root / "legends_gohighlevel" / "__init__.py"
    pkg_version = None
    if init_path.is_file():
        m = re.search(r'__version__\s*=\s*"([^"]+)"', init_path.read_text(encoding="utf-8-sig"))
        if m:
            pkg_version = m.group(1)

    if pkg_version:
        pyproject_path = root / "pyproject.toml"
        if pyproject_path.is_file():
            m_py = re.search(r'^version\s*=\s*"([^"]+)"', pyproject_path.read_text(encoding="utf-8-sig"), re.M)
            if not m_py or m_py.group(1) != pkg_version:
                errors.append(f"pyproject.toml version != package version ({pkg_version})")
        cff_path = root / "CITATION.cff"
        if cff_path.is_file():
            m_cff = re.search(r"^version:\s*(\S+)", cff_path.read_text(encoding="utf-8-sig"), re.M)
            if not m_cff or m_cff.group(1) != pkg_version:
                errors.append(f"CITATION.cff version != package version ({pkg_version})")
        cand_path = root / "docs" / "catalog-entry.candidate.json"
        if cand_path.is_file():
            cand_ver = json.loads(cand_path.read_text(encoding="utf-8-sig")).get("version")
            if cand_ver != pkg_version:
                errors.append(f"docs/catalog-entry.candidate.json version ({cand_ver}) != package version ({pkg_version})")
        changelog_path = root / "CHANGELOG.md"
        if changelog_path.is_file():
            if f"## {pkg_version} " not in changelog_path.read_text(encoding="utf-8-sig"):
                errors.append(f"CHANGELOG.md missing heading for {pkg_version}")
        readiness_path = root / "docs" / "RELEASE-READINESS.md"
        if readiness_path.is_file():
            if f"Release: `legends-gohighlevel` {pkg_version}." not in readiness_path.read_text(encoding="utf-8-sig"):
                errors.append(f"docs/RELEASE-READINESS.md version != package version ({pkg_version})")

    pack_path = root / "knowledge" / "gohighlevel" / "pack.json"
    if pack_path.is_file():
        try:
            pack = json.loads(pack_path.read_text(encoding="utf-8-sig"))
            if pack.get("schema") != "legends.knowledge-pack/v1" or pack.get("module") != "legends-gohighlevel":
                errors.append("Knowledge pack schema or module invalid.")
            if pkg_version and pack.get("version") != pkg_version:
                errors.append(f"Knowledge pack version ({pack.get('version')}) != package version ({pkg_version})")
            vault_dir = pack_path.parent / "vault"
            for f_entry in pack.get("files", []):
                v_target = vault_dir / f_entry.get("path", "")
                if not v_target.is_file():
                    errors.append(f"Pack file missing: {f_entry.get('path')}")
                elif hashlib.sha256(v_target.read_bytes()).hexdigest() != f_entry.get("sha256"):
                    errors.append(f"Pack file hash mismatch: {f_entry.get('path')}")
        except Exception as exc:
            errors.append(f"Invalid knowledge/gohighlevel/pack.json: {exc}")

    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if any(p in SKIP or p.endswith(".egg-info") for p in rel.parts):
            continue
        if path.is_symlink():
            errors.append(f"Symlink not allowed: {rel}")
            continue
        if not path.is_file():
            continue
        if path.name == ".env" or path.suffix.lower() in FORBIDDEN_FILES:
            errors.append(f"Forbidden file extension must not ship: {rel}")
            continue
        if path.suffix.lower() in {".png", ".webp"}:
            errors.extend(f"{rel}: {issue}" for issue in image_metadata_issues(path))
            continue
        if path.suffix not in TEXT_SUFFIXES and path.name not in {"LICENSE", "NOTICE", ".legends-module", ".legends-router-pin"}:
            continue
        text = path.read_text(encoding="utf-8-sig")
        if path.name != "check_release.py":
            for pattern in FORBIDDEN:
                if re.search(pattern, text):
                    errors.append(f"Possible private or EDR-sensitive residue ({pattern}): {rel}")
            if "\u2014" in text or "\u2013" in text:
                errors.append(f"Disallowed dash in copy: {rel}")
            if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]", text):
                errors.append(f"Forbidden control or replacement char in: {rel}")
        if path.suffix != ".md":
            continue
        for target_link in MARKDOWN_LINK_RE.findall(text):
            if target_link.startswith(("https://", "http://", "mailto:", "#")):
                continue
            cleaned = unquote(target_link.split("#", 1)[0].split("?", 1)[0])
            resolved = (path.parent / cleaned).resolve()
            if not resolved.is_relative_to(root.resolve()) or not resolved.exists():
                errors.append(f"Broken or external local link: {rel}: {target_link}")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Offline release checks.")
    parser.add_argument("--root", type=Path, default=ROOT)
    options = parser.parse_args()
    failures = check(options.root)
    print(json.dumps({"ok": not failures, "errors": failures}, indent=2))
    print(f"Release checks: {'FAIL' if failures else 'PASS'} ({len(failures)} issues)")
    sys.exit(bool(failures))
