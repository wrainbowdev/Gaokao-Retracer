"""生成便携分发包并检查本地密钥与测试素材未被打入。"""

import argparse
import hashlib
import importlib.metadata
import json
import shutil
import ssl
import sys
import os
import tempfile
import uuid
import zipfile
from pathlib import Path
from distillr import __version__


_LICENSE_NAMES = {"license", "licence", "copying", "copyright", "notice", "legal"}
_LICENSE_SUFFIXES = {"txt", "md", "rst", "html", "mit", "apache", "lesser", "bsd"}


def is_license_file(entry: Path) -> bool:
    """Match legal document filenames, not Python modules in licenses/."""
    if entry.is_absolute() or ".." in entry.parts or "__pycache__" in entry.parts:
        return False
    name = entry.name.casefold()
    stem, dot, suffix = name.partition(".")
    root = stem.replace("_", "-").split("-", 1)[0]
    return root in _LICENSE_NAMES and (not dot or suffix in _LICENSE_SUFFIXES)



def main():
    parser = argparse.ArgumentParser()
    credentials = parser.add_mutually_exclusive_group(required=True)
    credentials.add_argument("--key-file", type=Path)
    credentials.add_argument("--credential-store", action="store_true", help="从 Windows 凭据存储读取密钥，仅用于残留扫描")
    parser.add_argument("--release-dir", type=Path, default=Path("dist/Gaokao-Retracer"))
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    release = (root / args.release_dir).resolve()
    if not release.is_relative_to((root / "dist").resolve()) or release.name != "Gaokao-Retracer":
        raise SystemExit("分发目录必须是 dist 内的 Gaokao-Retracer 文件夹。")
    if not (release / "Gaokao-Retracer.exe").is_file():
        raise SystemExit("尚未生成 Windows 程序。")
    # 在分发阶段再次检查实际文件，防止只验证源程序而遗漏冻结运行时资源。
    internal = release / "_internal"
    runtime_ca = Path(ssl.__file__).with_name("codex-rejected-cas.pem")
    tls_dir = Path(sys.base_prefix) / "DLLs"
    suffix = "-x64.dll" if (tls_dir / "libssl-3-x64.dll").is_file() else ".dll"
    required_tls = [(tls_dir / name, internal / name)
                    for name in ("libcrypto-3" + suffix, "libssl-3" + suffix)]
    if runtime_ca.is_file():
        required_tls.append((runtime_ca, internal / runtime_ca.name))
    for source, target in required_tls:
        if not source.is_file() or not target.is_file():
            raise SystemExit("TLS 运行时文件不完整，停止分发。")
        if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(target.read_bytes()).digest():
            raise SystemExit("TLS 运行时文件与构建用 Python 不一致，停止分发。")
    # 复制实际安装依赖的许可文件，而非整个环境或工作目录。
    licenses = release / "third-party-licenses"
    licenses.mkdir(exist_ok=True)
    names = ["PySide6-Essentials", "shiboken6", "Pillow", "pypdfium2", "jsonschema",
             "jsonschema-specifications", "keyring", "pywin32-ctypes", "referencing",
             "rpds-py", "attrs", "jaraco.classes", "jaraco.context", "jaraco.functools",
             "more-itertools", "typing_extensions", "packaging", "setuptools"]
    versions = {}
    for name in names:
        distribution = importlib.metadata.distribution(name)
        versions[name] = distribution.version
        for entry in distribution.files or []:
            if is_license_file(Path(entry)):
                source = Path(distribution.locate_file(entry))
                if source.is_file():
                    target = licenses / name / str(entry).replace("..", "_")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
    (licenses / "versions.json").write_text(json.dumps(versions, indent=2), encoding="utf-8")
    for file in licenses.rglob("*"):
        if file.is_file() and file.name != "versions.json" and not is_license_file(file.relative_to(licenses)):
            raise SystemExit("Third-party license directory contains a non-license file; rebuild into a new output directory.")
    shutil.copyfile(root / "README.md", release / "使用说明.md")
    shutil.copytree(root / "skills/study-experience", release / "study-experience", dirs_exist_ok=True)
    if args.credential_store:
        from distillr.workspace import CredentialStore
        key = CredentialStore.get().strip()
    else:
        key = args.key_file.read_text(encoding="utf-8-sig").strip()
    if len(key) < 12:
        raise SystemExit("密钥检查输入无效；未显示内容。")
    needles = [key.encode("utf-8"), key.encode("utf-16-le"), key.encode("utf-16-be")]
    overlap = max(map(len, needles))
    files = list(release.rglob("*"))
    source_roots = [root / name for name in ("distillr", "scripts", "docs", "skills", "tests")]
    source_files = [p for base in source_roots for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    for path in [p for p in files if p.is_file()] + source_files:
        if path.is_relative_to(release):
            parts = [part.lower() for part in path.relative_to(release).parts]
            if any(part in {"samplematerials", "workspace", "sessions", "materials", "backups", "logs"} for part in parts):
                raise SystemExit("发现禁止分发的私有目录，停止打包。")
            if path.suffix.lower() == ".pdf" or "apikey" in path.name.lower() or "api_key" in path.name.lower():
                raise SystemExit("发现测试素材或密钥文件名，停止打包。")
        previous = b""
        with path.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                chunk = previous + block
                if any(needle in chunk for needle in needles):
                    raise SystemExit("检测到密钥残留，停止打包；未输出密钥或文件正文。")
                previous = chunk[-overlap:]
    archive = root / (args.archive or Path(f"dist/Gaokao-Retracer-{__version__}-{uuid.uuid4().hex[:12]}-Windows-x64.zip"))
    manifest = root / args.manifest if args.manifest else archive.with_suffix(".manifest.json")
    if manifest.exists():
        raise SystemExit("清单文件已存在，请指定新的文件名；已有文件未修改。")
    publish_archive(release, archive)
    report = {"version": __version__, "archive": archive.name, "size_bytes": archive.stat().st_size,
              "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
              "executable_sha256": hashlib.sha256((release / 'Gaokao-Retracer.exe').read_bytes()).hexdigest(),
              "secret_scan": "passed", "private_materials_check": "passed",
              "tls_resources_check": "passed",
              "files": len([p for p in release.rglob('*') if p.is_file()])}
    with manifest.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False))


def publish_archive(release: Path, archive: Path):
    """先在同目录完成并校验，再以不覆盖方式发布。"""
    if archive.exists():
        raise SystemExit("压缩包已存在，请指定新的文件名；原包未修改。")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=archive.parent, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as output:
            for path in sorted(release.rglob("*")):
                if path.is_file():
                    output.write(path, path.relative_to(release.parent))
        with zipfile.ZipFile(temporary) as output:
            if output.testzip() is not None:
                raise SystemExit("压缩包完整性校验失败。")
        try:
            if os.name == "nt":
                os.rename(temporary, archive)  # Windows 上目标存在时拒绝覆盖。
            else:
                os.link(temporary, archive)
        except FileExistsError:
            raise SystemExit("压缩包已存在，请指定新的文件名；原包未修改。") from None
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
