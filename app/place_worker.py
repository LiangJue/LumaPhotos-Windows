"""Drive-friendly bounded I/O for the current library's position index."""

import concurrent.futures as cf
import os
import time
from collections import deque

from .workload import foreground_busy, lower_priority, memory_pressure

# The UI never asks for another batch. These are internal I/O limits only.
BLOCK = 8
MAX_IN_FLIGHT = 2


def disk_order(entries):
    """Keep adjacent names in the same folder together across annual sources."""

    def order(a):
        path = a["_file"]["path"]
        return (os.path.normcase(str(path.parent)), os.path.normcase(path.name))

    return sorted(entries, key=order)


def batches(entries, read, cancel):
    """Start serially on cached files. Overlap up to two runs on slow media.

    No thread reads ahead of the small window. Drain already read items on
    pause, reduce prefetch for the foreground viewer and never decode pixels.
    """
    if cancel.is_set():
        return
    start = 0
    pressure = False

    def block(group):
        result = []
        stalled = False
        t = time.monotonic()
        for item in group:
            if cancel.is_set():
                break
            try:
                result.append(read(item))
            except MemoryError:
                stalled = True
                break
        return result, stalled, time.monotonic() - t

    # Measure actual storage delay instead of guessing USB disk type. Python
    # thread scheduling is more expensive than a cached metadata-only read.
    with cf.ThreadPoolExecutor(
        max_workers=MAX_IN_FLIGHT, thread_name_prefix="PlaceIO", initializer=lower_priority
    ) as pool:
        queue = deque()
        budget = 1
        recent = deque(maxlen=8)
        while queue or start < len(entries):
            if not pressure and not cancel.is_set() and memory_pressure():
                pressure = True
            if not pressure and not cancel.is_set():
                occupied = foreground_busy()
                window = 1 if occupied else budget
                if occupied and not queue:
                    cancel.wait(0.025)
                while not cancel.is_set() and len(queue) < window and start < len(entries):
                    group = entries[start : start + BLOCK]
                    start += len(group)
                    if window == 1 and not queue:
                        queue.append(block(group))
                    else:
                        queue.append(pool.submit(block, group))
            if not queue:
                break
            head = queue.popleft()
            rows, limited, elapsed = head.result() if isinstance(head, cf.Future) else head
            if limited:
                pressure = True
            if rows:
                recent.append(elapsed / len(rows))
                if len(recent) >= 2:
                    latency = sum(recent) / len(recent)
                    if latency > 0.0015:
                        budget = MAX_IN_FLIGHT
                    elif latency < 0.0006:
                        budget = 1
                yield rows
        if pressure:
            raise MemoryError("insufficient memory")
