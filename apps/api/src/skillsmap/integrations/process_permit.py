"""OS-owned, nonblocking permit shared by API/worker processes on one host."""
from contextlib import contextmanager
import errno
import os
from pathlib import Path
from skillsmap.core.errors import ApiFailure


@contextmanager
def process_permit(path):
    handle = None
    acquired = False
    try:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        handle = target.open("a+b")
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError as error:
            if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise ApiFailure("RATE_LIMITED", "AI 正在处理其他请求，请稍后重试", 429, True,
                                 stage="admission", reason="busy") from None
            raise
        yield
    except OSError:
        raise ApiFailure("JOB_FAILED", "AI 调用锁不可用，请检查服务端运行目录权限", 503,
                         stage="admission", reason="not_configured") from None
    finally:
        if handle:
            try:
                if acquired:
                    handle.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()
