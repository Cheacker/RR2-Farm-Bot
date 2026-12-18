"""Single-instance lock: an OS file lock held for the life of the process.

Two supervisors (or two bots) driving the same emulator fight over every tap.
The lock is released by the OS when the process ends, even on a crash or a kill,
so a leftover lock file never blocks a later start.
"""
import os

_held = []          # keep the open handles alive for the life of the process


def acquire(path, what):
    """Takes the lock at `path`. Returns None on success, or the holder's PID text
    if another process holds it. `what` only labels the PID line for humans."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    f = open(path, "a+", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)   # byte 0 = the lock
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        try:
            with open(path, encoding="utf-8", errors="replace") as r:
                r.seek(1)                     # byte 0 is the locked byte (Windows can't read it)
                return r.read().strip() or "unknown pid"
        except OSError:                       # Windows: the holder's byte range is unreadable
            return "unknown pid"
    f.seek(0)
    f.truncate()
    f.write(f" pid {os.getpid()} ({what})\n")
    f.flush()
    _held.append(f)
    return None


def is_held(path):
    """True if another process holds the lock at `path`. Does not take it."""
    if not os.path.exists(path):
        return False
    with open(path, "a+", encoding="utf-8") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except OSError:
            return True
    return False
