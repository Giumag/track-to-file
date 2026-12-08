"""Exclusive, process-lifetime lock for a desktop application data directory."""
from __future__ import annotations

import errno
import os
import stat
from pathlib import Path


class InstanceBusyError(RuntimeError):
    """Another worker holds the same state lock."""


def acquire_instance_lock(runtime: Path) -> int:
    """Return a non-inheritable descriptor; keep it open until process exit.

    Never unlink the lock file: on POSIX that could allow a second inode to
    be locked while the first is still held. No PID or secret is stored.
    """
    runtime.mkdir(parents=True, exist_ok=True)
    path = runtime / "desktop.lock"
    if path.is_symlink():
        raise OSError("Desktop lock must not be a symbolic link.")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("Desktop lock must be a regular file.")
        os.set_inheritable(fd, False)
        os.lseek(fd, 0, os.SEEK_SET)
        if os.name == "nt":
            import msvcrt

            # Windows permits locking a byte beyond EOF; no file write needed.
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno in {errno.EACCES, errno.EAGAIN} or getattr(exc, "winerror", None) == 33:
            raise InstanceBusyError("Another desktop worker is using this data directory.") from exc
        raise
    except BaseException:
        os.close(fd)
        raise
    return fd
