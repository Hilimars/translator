"""后台任务：在 QThread 里跑耗时函数，结果通过信号回到主线程。"""
from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

log = logging.getLogger("translator.worker")


class Task(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any,
                 fn_kwargs: dict[str, Any] | None = None,
                 on_done: Callable[[Any], None] | None = None,
                 on_error: Callable[[str], None] | None = None,
                 on_finished: Callable[[], None] | None = None,
                 parent: QThread | None = None):
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = fn_kwargs or {}
        if on_done is not None:
            self.done.connect(on_done)
        if on_error is not None:
            self.failed.connect(on_error)
        if on_finished is not None:
            self.finished.connect(on_finished)

    def run(self) -> None:  # noqa: D401
        try:
            result = self._fn(*self._args, **self._kwargs)
        except Exception as e:  # noqa: BLE001
            log.exception("后台任务失败")
            self.failed.emit(str(e) or type(e).__name__)
        else:
            self.done.emit(result)


class TaskRunner:
    """集中持有运行中的 Task，防止被垃圾回收。"""

    def __init__(self) -> None:
        self._tasks: set[Task] = set()

    def run(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Task:
        task = Task(fn, *args, **kwargs)
        self._tasks.add(task)
        task.finished.connect(lambda t=task: self._tasks.discard(t))
        task.start()
        return task

    @property
    def busy(self) -> bool:
        return any(t.isRunning() for t in self._tasks)

    def wait_all(self, ms: int = 3000) -> None:
        for t in list(self._tasks):
            t.wait(ms)
