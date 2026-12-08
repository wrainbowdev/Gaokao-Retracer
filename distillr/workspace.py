"""仅在指定私有工作区保存会话，不将 API key 序列化。"""

from __future__ import annotations

import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from .errors import UserError
from .library import atomic_json, fingerprint, library_filename, load_library_snapshot, now, read_json


def default_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Distillr"


class Workspace:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else default_root()
        for name in ("sessions", "materials", "libraries", "backups"):
            (self.root / name).mkdir(parents=True, exist_ok=True)

    def move_library(self, source: Path) -> Path:
        """校验后移入工作库目录；先安全复制，确认完整后才移除源文件。"""
        # 只解析父目录，保留末级符号链接；复制目标内容后仅移除传入的链接本身。
        source = Path(source)
        source = source.parent.resolve() / source.name
        data, original = load_library_snapshot(source)
        directory = (self.root / "libraries").resolve()
        if source.parent == directory and not source.is_symlink():
            return source
        destination = directory / source.name
        while True:
            try:
                output = destination.open("xb")
                break
            except FileExistsError:
                destination = directory / f"{source.stem}-{uuid.uuid4().hex[:8]}.json"
            except OSError:
                raise UserError("无法保存经验库，请检查工作目录权限和磁盘空间。源文件未移动。") from None
        try:
            with output, source.open("rb") as incoming:
                shutil.copyfileobj(incoming, output)
                output.flush()
                os.fsync(output.fileno())
        except OSError:
            destination.unlink(missing_ok=True)
            raise UserError("无法保存完整的经验库，请检查权限和磁盘空间。源文件未移动。") from None
        try:
            copied, snapshot = load_library_snapshot(destination)
            if snapshot != original or copied != data or fingerprint(source) != original:
                raise UserError("移动期间源文件发生变化，源文件已保留。请检查工作目录中的副本后重试。")
            source.unlink()
        except OSError:
            raise UserError(f"移动未完成，源文件未移除。请检查权限和磁盘空间；工作目录中可能保留副本：{destination.name}") from None
        return destination

    def new_session(self, mode: str, *, filename_title: str | None = None, **values) -> dict:
        if mode not in {"consult", "contribute"}:
            raise UserError("未知会话模式。")
        session = {"id": str(uuid.uuid4()), "mode": mode,
                   "created_at": now(), "updated_at": now(), "history": [], **values}
        if any("key" in key.lower() or "token" in key.lower() for key in session):
            raise UserError("会话含禁止保存的密钥字段。")
        title = filename_title or ("贡献经验" if mode == "contribute" else "学习咨询")
        name = library_filename(title)[:-5]
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = self.root / "sessions" / f"{name}-{stamp}-{session['id']}.json"
        atomic_json(path, session, expected=None, check_conflict=True)
        return session

    def session_path(self, session_id: str) -> Path:
        try:
            parsed = uuid.UUID(session_id)
        except (ValueError, TypeError):
            raise UserError("会话标识无效。") from None
        if str(parsed) != session_id:
            raise UserError("会话标识无效。")
        directory = self.root / "sessions"
        legacy = directory / f"{session_id}.json"
        matches = ([legacy] if legacy.exists() else []) + list(directory.glob(f"*-{session_id}.json"))
        if len(matches) > 1:
            raise UserError("发现重复的会话文件，请保留一个后重试。")
        return matches[0] if matches else legacy

    def save_session(self, session: dict) -> None:
        # session 的调用方只允许放状态和历史，不放 ModelConfig。
        if any("key" in key.lower() or "token" in key.lower() for key in session):
            raise UserError("会话含禁止保存的密钥字段。")
        session["updated_at"] = now()
        atomic_json(self.session_path(session["id"]), session)

    def load_session(self, path: Path) -> dict:
        session = read_json(path)
        if not isinstance(session, dict) or session.get("mode") not in {"consult", "contribute"}:
            raise UserError("所选文件不是有效的会话进度。")
        self.session_path(session.get("id"))
        if not isinstance(session.get("history"), list):
            raise UserError("会话历史格式无效。")
        return session

    def sessions(self, mode: str) -> list[tuple[Path, dict]]:
        result = []
        for path in (self.root / "sessions").glob("*.json"):
            try:
                session = self.load_session(path)
                if session["mode"] == mode:
                    result.append((path, session))
            except UserError:
                continue
        return sorted(result, key=lambda pair: pair[1]["updated_at"], reverse=True)

    def save_preferences(self, data: dict) -> None:
        allowed = {"base_url", "model", "max_tokens", "thinking", "library_paths", "reasoning_effort"}
        if set(data) - allowed:
            raise UserError("设置包含禁止保存的字段。")
        atomic_json(self.root / "settings.json", data)

    def preferences(self) -> dict:
        path = self.root / "settings.json"
        return read_json(path) if path.exists() else {}


class CredentialStore:
    """只接受 Windows 原生凭据后端，禁止降级成明文文件。"""

    @staticmethod
    def _backend():
        try:
            from keyring.backends.Windows import WinVaultKeyring
            return WinVaultKeyring()
        except Exception:
            raise UserError("Windows 凭据存储不可用，可改为仅本次输入密钥。") from None

    @classmethod
    def get(cls) -> str:
        try:
            return cls._backend().get_password("Distillr", "model-api-key") or ""
        except Exception:
            return ""

    @classmethod
    def set(cls, key: str) -> None:
        try:
            cls._backend().set_password("Distillr", "model-api-key", key)
        except Exception:
            raise UserError("无法保存到 Windows 凭据存储。密钥仍仅用于本次会话。") from None

    @classmethod
    def delete(cls) -> None:
        try:
            cls._backend().delete_password("Distillr", "model-api-key")
        except Exception:
            raise UserError("无法移除已保存的凭据。可在 Windows 凭据管理器中移除 Distillr。") from None

    @classmethod
    def probe(cls) -> dict:
        """仅供验收：独立临时命名空间，不读取或覆盖正常服务中的密钥。"""
        report = {"kind": "temporary-dummy-credential-probe", "real_key_used": False}
        service = "Distillr-simulation-" + uuid.uuid4().hex
        user = "temporary-test-value"
        dummy = "non-secret-dummy-" + uuid.uuid4().hex
        backend = None
        written = False
        try:
            backend = cls._backend()
            backend.set_password(service, user, dummy)
            written = True
            report["roundtrip"] = backend.get_password(service, user) == dummy
            backend.delete_password(service, user)
            written = False
            report["removed"] = backend.get_password(service, user) is None
            report["success"] = report["roundtrip"] and report["removed"]
        except Exception:
            report["success"] = False
            report["error"] = "Windows 原生凭据测试未完成；未输出凭据或第三方异常正文。"
        finally:
            if written and backend:
                try:
                    backend.delete_password(service, user)
                    report["cleanup"] = True
                except Exception:
                    report["cleanup"] = False
        return report
