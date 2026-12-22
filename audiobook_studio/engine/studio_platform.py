"""OS integration shared by the CLI, Studio API and render workers."""
import errno
import os
import subprocess

# Keep tools such as FFmpeg from creating a console behind the desktop window.
CONSOLE_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def lock_exclusive(file):
    """Try to lock a dedicated lock file until close. Never wait for a renderer."""
    if os.name == 'nt':
        import msvcrt
        # Windows locks byte ranges, even beyond EOF. Always lock the first byte.
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise BlockingIOError('Studio already has this library open.') from exc
            raise
    else:
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


def physical_memory():
    """Total physical RAM in bytes, or None if unavailable."""
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ('length', wintypes.DWORD), ('load', wintypes.DWORD),
                ('physical', ctypes.c_ulonglong), ('available', ctypes.c_ulonglong),
                ('pagefile', ctypes.c_ulonglong), ('available_pagefile', ctypes.c_ulonglong),
                ('virtual', ctypes.c_ulonglong), ('available_virtual', ctypes.c_ulonglong),
                ('extended', ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.physical
        return None
    try:
        return os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
    except (AttributeError, ValueError, OSError):
        return None
