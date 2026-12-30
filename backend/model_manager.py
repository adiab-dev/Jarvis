"""Explicit loading of the local Strata model."""
import os
import threading
import time
from contextlib import contextmanager

import requests

from strata_client import BASE_URL, MODEL

_lock = threading.Lock()
_loading = False
_unloading = False
_error = None
_last_activity = None
_active = 0
_inactivity_unloaded = False
_stop = threading.Event()
_watcher = None
INACTIVITY_SECONDS = 5 * 60


def _headers():
    key = os.environ.get("STRATA_API_KEY")
    return {"Authorization": f"Bearer {key}"} if key else {}


def model_status():
    global _last_activity, _inactivity_unloaded
    with _lock:
        if _loading:
            return {"state": "loading"}
        if _unloading:
            return {"state": "unloading"}
    try:
        response = requests.get(BASE_URL + "/health", headers=_headers(), timeout=3)
        response.raise_for_status()
        health = response.json()
        if health.get("service") != "strata":
            return {"state": "unavailable"}
        if health.get("loaded") is True:
            with _lock:
                if _last_activity is None:
                    _last_activity = time.monotonic()
                _inactivity_unloaded = False
            return {"state": "loaded"}
    except (requests.RequestException, ValueError):
        return {"state": "unavailable"}
    with _lock:
        if _loading:
            return {"state": "loading"}
        if _unloading:
            return {"state": "unloading"}
        _last_activity = None
        return {"state": "error" if _error else "unloaded",
                **({"reason": "inactivity"} if _inactivity_unloaded else {}),
                **({"error": _error} if _error else {})}


def _load():
    global _loading, _error, _last_activity
    try:
        response = requests.post(BASE_URL + "/v1/load", json={"model": MODEL},
                                 headers=_headers(), timeout=1800)
        response.raise_for_status()
        with _lock:
            _last_activity = time.monotonic()
    except (requests.RequestException, ValueError) as error:
        with _lock:
            _error = str(error)
    finally:
        with _lock:
            _loading = False


def start_loading():
    global _loading, _error, _inactivity_unloaded
    if model_status()["state"] == "loaded":
        return {"state": "loaded"}
    with _lock:
        if _unloading:
            return {"state": "unloading"}
        if _loading:
            return {"state": "loading"}
        _loading, _error = True, None
        _inactivity_unloaded = False
    threading.Thread(target=_load, daemon=True).start()
    return {"state": "loading"}


@contextmanager
def model_activity():
    """Keep the model resident while an inference request is running."""
    global _active, _last_activity
    with _lock:
        if _unloading:
            raise RuntimeError("Model is unloading due to inactivity.")
        _active += 1
        _last_activity = time.monotonic()
    try:
        yield
    finally:
        with _lock:
            _active -= 1
            _last_activity = time.monotonic()


def check_inactivity():
    global _unloading, _last_activity, _inactivity_unloaded
    with _lock:
        if (_loading or _unloading or _active or _last_activity is None
                or time.monotonic() - _last_activity < INACTIVITY_SECONDS):
            return
        _unloading = True
    try:
        response = requests.post(BASE_URL + "/v1/unload", json={"model": MODEL},
                                 headers=_headers(), timeout=1800)
        response.raise_for_status()
        with _lock:
            _inactivity_unloaded = True
            _last_activity = None
    except (requests.RequestException, ValueError):
        # A busy server can reject unloading. Retry after another idle period.
        with _lock:
            _last_activity = time.monotonic()
    finally:
        with _lock:
            _unloading = False


def start_watchdog():
    global _watcher
    with _lock:
        if _watcher and _watcher.is_alive():
            return
        _stop.clear()
        def watch():
            while not _stop.wait(2):
                check_inactivity()
        _watcher = threading.Thread(target=watch, daemon=True, name="strata-idle")
        _watcher.start()


def stop_watchdog():
    _stop.set()
