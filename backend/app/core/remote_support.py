"""Remote Support Installer v1.0 asset loader and integrity verifier.

Single source of truth for the standalone installers, rollback scripts,
documentation and SHA-256 checksums living in `<repo_root>/remote-support/`.
Both the `/api/v1/remote-support/*` endpoints and `system_scripts.py` read
from this module so downloadable files and library scripts never drift.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

_CORE_DIR = Path(__file__).resolve().parent
_BACKEND_ROOT = _CORE_DIR.parents[1]
_REPO_ROOT = _CORE_DIR.parents[2]


class RemoteSupportError(RuntimeError):
    """Raised when the remote-support asset bundle cannot be read."""


@dataclass(frozen=True)
class AssetSpec:
    key: str
    relative_path: str
    filename: str
    platform: str
    kind: str  # "installer" | "rollback"
    title: str
    description: str
    content_type: str = "text/plain; charset=utf-8"


@dataclass(frozen=True)
class DocSpec:
    key: str
    relative_path: str
    filename: str
    title: str


FILE_CATALOG: tuple[AssetSpec, ...] = (
    AssetSpec(
        key="install-windows",
        relative_path="installers/windows/install-windows.ps1",
        filename="install-windows.ps1",
        platform="windows",
        kind="installer",
        title="Instalador Windows (PowerShell)",
        description="Provisiona Tailscale (MSI oficial assinado + Unattended + tratamento 401), OpenSSH Server/Client, usuário darckware (SID S-1-5-32-544), PowerShell padrão e firewall Darckware-SSH-Tailscale.",
    ),
    AssetSpec(
        key="install-linux",
        relative_path="installers/linux/install-linux.sh",
        filename="install-linux.sh",
        platform="linux",
        kind="installer",
        title="Instalador Linux (Bash)",
        description="Provisiona Tailscale oficial, OpenSSH Server/Client, usuário darckware (sudo/wheel sem NOPASSWD) e firewall (UFW, firewalld, nftables ou iptables) em Ubuntu, Debian, Rocky, AlmaLinux e RHEL.",
    ),
    AssetSpec(
        key="rollback-windows",
        relative_path="rollback/rollback-windows.ps1",
        filename="rollback-windows.ps1",
        platform="windows",
        kind="rollback",
        title="Rollback Windows (PowerShell)",
        description="Remove a regra Darckware-SSH-Tailscale, restaura OpenSSH-Server-In-TCP e DefaultShell a partir do backup; remoção do usuário e logout Tailscale opcionais.",
    ),
    AssetSpec(
        key="rollback-linux",
        relative_path="rollback/rollback-linux.sh",
        filename="rollback-linux.sh",
        platform="linux",
        kind="rollback",
        title="Rollback Linux (Bash)",
        description="Remove as regras de firewall criadas pelo instalador (UFW, firewalld, nftables ou iptables); remoção do usuário e logout Tailscale opcionais.",
    ),
)

DOC_CATALOG: tuple[DocSpec, ...] = (
    DocSpec(key="installation", relative_path="docs/INSTALLATION.md", filename="INSTALLATION.md", title="Instruções de Instalação"),
    DocSpec(key="security", relative_path="docs/SECURITY.md", filename="SECURITY.md", title="Segurança"),
    DocSpec(key="troubleshooting", relative_path="docs/TROUBLESHOOTING.md", filename="TROUBLESHOOTING.md", title="Troubleshooting"),
    DocSpec(key="rollback", relative_path="docs/ROLLBACK.md", filename="ROLLBACK.md", title="Rollback"),
)

_FILES_BY_KEY = {item.key: item for item in FILE_CATALOG}
_DOCS_BY_KEY = {item.key: item for item in DOC_CATALOG}


def bundle_root() -> Path:
    """Locate the remote-support directory (works in host dev, pytest, and Docker)."""
    for candidate in (_REPO_ROOT / "remote-support", _BACKEND_ROOT / "remote-support"):
        if (candidate / "VERSION").is_file():
            return candidate
    raise RemoteSupportError("Diretorio remote-support nao encontrado")


def read_version() -> str:
    return (bundle_root() / "VERSION").read_text(encoding="utf-8").strip()


def read_changelog() -> str:
    path = bundle_root() / "CHANGELOG.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def parse_checksums() -> dict[str, str]:
    path = bundle_root() / "checksums.sha256"
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, rel = parts[0].lower(), parts[1].strip().lstrip("*./")
        if len(digest) == 64:
            out[rel] = digest
    return out


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def get_file_spec(file_key: str) -> AssetSpec | None:
    return _FILES_BY_KEY.get(file_key)


def get_doc_spec(doc_key: str) -> DocSpec | None:
    return _DOCS_BY_KEY.get(doc_key)


def read_file_bytes(file_key: str) -> tuple[AssetSpec, bytes, str, bool]:
    spec = _FILES_BY_KEY.get(file_key)
    if spec is None:
        raise KeyError(file_key)
    root = bundle_root()
    path = (root / spec.relative_path).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise RemoteSupportError(f"Arquivo remote-support ausente: {spec.relative_path}")
    data = path.read_bytes()
    actual = sha256_bytes(data)
    expected = parse_checksums().get(spec.relative_path)
    return spec, data, actual, (expected is not None and actual == expected)


def read_doc_markdown(doc_key: str) -> tuple[DocSpec, str]:
    spec = _DOCS_BY_KEY.get(doc_key)
    if spec is None:
        raise KeyError(doc_key)
    root = bundle_root()
    path = (root / spec.relative_path).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise RemoteSupportError(f"Documento remote-support ausente: {spec.relative_path}")
    return spec, path.read_text(encoding="utf-8")


def load_installer_script(platform: str) -> str:
    """Return the canonical installer text for `system_scripts.py`."""
    key = "install-windows" if platform == "windows" else "install-linux" if platform == "linux" else ""
    if not key:
        raise ValueError(f"Unsupported remote-support installer platform: {platform}")
    _, data, _, _ = read_file_bytes(key)
    return data.decode("utf-8")


def build_bundle_info() -> dict:
    version = read_version()
    checksums = parse_checksums()
    root = bundle_root()
    files = []
    all_valid = True
    for spec in FILE_CATALOG:
        path = (root / spec.relative_path).resolve()
        data = path.read_bytes()
        actual = sha256_bytes(data)
        expected = checksums.get(spec.relative_path)
        valid = expected is not None and actual == expected
        if not valid:
            all_valid = False
        files.append(
            {
                "key": spec.key,
                "filename": spec.filename,
                "relative_path": spec.relative_path,
                "platform": spec.platform,
                "kind": spec.kind,
                "title": spec.title,
                "description": spec.description,
                "size_bytes": len(data),
                "sha256": actual,
                "checksum_valid": valid,
            }
        )
    docs = [
        {"key": d.key, "title": d.title, "filename": d.filename}
        for d in DOC_CATALOG
    ]
    return {
        "version": version,
        "checksums_valid": all_valid,
        "files": files,
        "docs": docs,
        "changelog": read_changelog(),
    }
