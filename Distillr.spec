"""Windows 构建配置；不收集用户资料或项目目录中的任意数据。"""
import os
import ssl
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH)
data_files, binaries, hidden = [], [], []
data_files.append((str(root / "distillr/assets"), "distillr/assets"))
# 构建环境的 ssl 模块可能依赖附带的公开证书资源。冻结后 ssl.__file__
# 位于 _internal；必须保留同目录资源，否则创建 SSLContext 就会抛出 ENOENT。
runtime_ca = Path(ssl.__file__).with_name("codex-rejected-cas.pem")
if runtime_ca.is_file():
    data_files.append((str(runtime_ca), "."))
# 保持 Python 的 _ssl.pyd 与 OpenSSL 来自同一运行时，避免 PATH 中的
# Poppler 等工具把同名 DLL 带入程序。
tls_dir = Path(sys.base_prefix) / "DLLs"
tls_suffix = "-x64.dll" if (tls_dir / "libssl-3-x64.dll").is_file() else ".dll"
tls_binaries = {name: tls_dir / name for name in
                ("libcrypto-3" + tls_suffix, "libssl-3" + tls_suffix)}
for name, source in tls_binaries.items():
    if not source.is_file():
        raise RuntimeError("构建环境缺少 Python TLS 依赖：" + name)
    binaries.append((str(source), "."))
for package in ("pypdfium2", "pypdfium2_raw"):
    package_data, package_binaries, package_hidden = collect_all(package)
    data_files += package_data
    binaries += package_binaries
    hidden += package_hidden

analysis = Analysis(
    [str(root / "scripts/launch.py")], pathex=[str(root)], binaries=binaries,
    datas=data_files, hiddenimports=hidden, hookspath=[], hooksconfig={},
    runtime_hooks=[], excludes=["tkinter", "pytest", "yaml"], noarchive=False,
)
# Qt 的 Windows 构建使用系统原生 ICU；构建机 PATH 中另有带版本后缀的 ICU，
# 自动收集会错误覆盖原生 ABI。保留系统依赖，禁止把该同名第三方 DLL 打入包。
analysis.binaries = [entry for entry in analysis.binaries
                     if Path(entry[0]).name.lower() != "icuuc.dll"]
analysis.binaries = [(entry[0], str(tls_binaries[entry[0]]), entry[2])
                     if entry[0] in tls_binaries else entry for entry in analysis.binaries]
archive = PYZ(analysis.pure)
executable = EXE(
    archive, analysis.scripts, [], exclude_binaries=True, name="Gaokao-Retracer",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=os.environ.get("DISTILLR_BUILD_CONSOLE") == "1",
    disable_windowed_traceback=False,
)
bundle = COLLECT(executable, analysis.binaries, analysis.datas,
                 strip=False, upx=False, name="Gaokao-Retracer")
