"""Process identity helpers so every Speak a Loud component shows its own
clear name and icon in process lists (ps / htop / task manager) and the
window manager's app list — without any third-party dependency.

On Linux, a process's short name (the one shown in `ps`/`htop`/top, limited to
15 characters) can be changed in-place via ``/proc/self/comm``, which this
module uses. It is a safe no-op on other platforms.
"""

from __future__ import annotations

import sys

__all__ = ["set_process_name"]

# Maximum length of a process comm name on Linux (the kernel truncates at 15
# bytes excluding the NUL terminator).
_COMM_MAX_LEN = 15


def set_process_name(name: str) -> None:
    """Set this process's short name (shown by ``ps``/``htop``/task manager).

    Safe no-op on platforms without ``/proc/self/comm`` or when write fails.
    """
    trimmed = name[:_COMM_MAX_LEN]
    if sys.platform != "linux":
        return
    try:
        with open("/proc/self/comm", "w", encoding="utf-8") as fh:
            fh.write(trimmed)
    except OSError:
        # comm is unwritable or /proc is not mounted — nothing we can do here.
        pass
