"""
Background polling of hardware state.

All core reads (sysfs, /proc, nvidia-smi) run on a worker thread so the
window never stalls; results arrive on the GUI thread through Qt signals.
"""

import logging
import time
import traceback

from PySide6.QtCore import QObject, QRunnable, QThread, QThreadPool, QTimer, Signal, Slot

from ..core import cpu, fans, gpu, power, rgb

POLL_INTERVAL_MS = 1500
DAEMON_RETRY_POLLS = 6   # look for a daemon that isn't running every ~9 s

log = logging.getLogger("openomen")


class _StatsWorker(QObject):
    updated = Signal(dict)

    def __init__(self):
        super().__init__()
        self._sampler = None
        self._timer = None
        self._gpus = gpu.NvidiaSleepGuard()
        self._daemon = None          # connection to openomen-daemon, for its rules
        self._daemon_wait = 0        # polls until the next connection attempt

    def _read_daemon(self):
        """
        The daemon's settings (rules, temperature safety net), or None when
        it isn't running. Without one, only look again every few polls.
        """
        from ..core.errors import OpenOMENError
        from ..daemon import client
        if self._daemon is None:
            if self._daemon_wait > 0:
                self._daemon_wait -= 1
                return None
            self._daemon = client.connect()
            if self._daemon is None:
                self._daemon_wait = DAEMON_RETRY_POLLS
                return None
        try:
            return self._daemon.get_settings()
        except OpenOMENError:
            # Stopped or restarted (e.g. updated): connect again next time.
            self._daemon.close()
            self._daemon = None
            return None

    @Slot()
    def start(self):
        # Created here so the timer lives on the worker thread.
        self._sampler = cpu.CpuSampler()
        try:
            self._sampler.sample()  # prime, so the first tick has real usage
        except OSError:
            pass
        self._timer = QTimer()
        self._timer.setInterval(POLL_INTERVAL_MS)
        self._timer.timeout.connect(self.poll)
        self._timer.start()
        QTimer.singleShot(300, self.poll)

    @Slot()
    def poll(self):
        snapshot = {"time": time.time()}
        for key, read in (
            ("fan", fans.get_fan_status),
            ("power", power.get_power_status),
            ("cpu", lambda: cpu.get_cpu_stats(self._sampler)),
            ("gpus", lambda: [gpu.public(g) for g in self._gpus.query()]),
            ("rgb", rgb.get_rgb_status),
            ("daemon", self._read_daemon),
        ):
            try:
                snapshot[key] = read()
            except Exception:  # one broken sensor must not stop the dashboard
                log.error(f"Error while reading {key}:\n{traceback.format_exc()}")
                snapshot[key] = None
        self.updated.emit(snapshot)

    @Slot()
    def stop(self):
        if self._timer:
            self._timer.stop()

    @Slot()
    def resume(self):
        """ Poll right away, then on the timer again. """
        if self._timer and not self._timer.isActive():
            self._gpus.reset()
            self._timer.start()
            self.poll()

    @Slot()
    def wake_gpu(self):
        self._gpus.wake()
        if self._timer and self._timer.isActive():
            self._timer.start()  # restart the interval, this poll replaces the next tick
            self.poll()


class StatsPoller(QObject):
    """ Emits `updated(snapshot)` every POLL_INTERVAL_MS with fan/power/cpu/gpu/rgb state,
        and the daemon's rules ("daemon": None when it isn't running). """

    updated = Signal(dict)
    _stop_requested = Signal()
    _resume_requested = Signal()
    _wake_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._thread.setObjectName("openomen-poller")
        self._worker = _StatsWorker()
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.start)
        self._worker.updated.connect(self.updated)
        self._stop_requested.connect(self._worker.stop)
        self._resume_requested.connect(self._worker.resume)
        self._wake_requested.connect(self._worker.wake_gpu)

    def start(self):
        self._thread.start()

    def pause(self):
        """ Stop reading hardware, e.g. while the window can't be seen. """
        if self._thread.isRunning():
            self._stop_requested.emit()

    def resume(self):
        """ Read right away and keep polling. Does nothing if already polling. """
        if self._thread.isRunning():
            self._resume_requested.emit()

    def wake_gpu(self):
        """ Read a sleeping NVIDIA card for a short while (see gpu.NvidiaSleepGuard). """
        if self._thread.isRunning():
            self._wake_requested.emit()

    def stop(self):
        """ Stop polling and wait for the worker thread. Safe to call more than once. """
        if not self._thread.isRunning():
            return
        self._stop_requested.emit()
        self._thread.quit()
        self._thread.wait(5000)


class _Task(QRunnable):
    class _Signals(QObject):
        done = Signal(object, object)  # result, error

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = self._Signals()

    def run(self):
        try:
            self.signals.done.emit(self.fn(), None)
        except Exception as e:  # handed to the callback
            self.signals.done.emit(None, e)


_running = set()


def run_in_background(fn, callback):
    """ Run fn() on the thread pool and call callback(result, error) on the GUI thread. """
    task = _Task(fn)
    _running.add(task)

    def finished(result, error):
        _running.discard(task)
        callback(result, error)

    task.signals.done.connect(finished)
    QThreadPool.globalInstance().start(task)
