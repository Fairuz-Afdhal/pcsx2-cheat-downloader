"""Runs a blocking callable on a background QThread so the UI never freezes on network I/O."""
from PySide6.QtCore import QObject, QThread, Signal


class _Worker(QObject):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn()
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.succeeded.emit(result)


def run_in_background(owner, fn, on_success, on_error) -> QThread:
    """Run fn() on a worker thread; on_success(result) or on_error(message) fires back on
    the UI thread. `owner` must outlive the call and keep a reference to the returned thread
    (e.g. append it to a list on the calling widget) so it isn't garbage-collected mid-run."""
    thread = QThread(owner)
    worker = _Worker(fn)
    worker.moveToThread(thread)
    thread._worker = worker  # keep it alive - moveToThread doesn't set Qt ownership

    thread.started.connect(worker.run)
    worker.succeeded.connect(on_success)
    worker.failed.connect(on_error)
    worker.succeeded.connect(thread.quit)
    worker.failed.connect(thread.quit)
    thread.finished.connect(worker.deleteLater)

    thread.start()
    return thread
