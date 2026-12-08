"""有界读取与跨进程协作写锁。锁文件保留，避免删除后产生不同锁对象。"""

import os
from contextlib import contextmanager
from pathlib import Path

from .errors import UserError


def bounded_read(path: Path, limit: int, message: str) -> bytes:
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > limit:
            raise UserError(message)
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise UserError(message)
    return raw


@contextmanager
def write_lock(path: Path):
    """仅约束使用本函数的写入者；外部编辑器仍需依靠指纹检测。"""
    lock_path = path.resolve().with_name(path.name + ".lock")
    with lock_path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX)
        except OSError as exc:
            raise UserError("文件正被其他操作保存，请稍后重试。") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)
