#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Admission control that gives image inference priority over queued GPU work."""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator


class GpuAdmissionGate:
    """Give images priority and prevent GPU workloads from overlapping them.

    A running GPU operation is allowed to finish. Once an image is queued, new
    text, motion, and HyperFrames GPU work waits; the image starts as soon as
    current GPU work drains. CPU-only HyperFrames work does not use this gate.
    """

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._image_waiters = 0
        self._active_images = 0
        self._active_background = 0

    @contextmanager
    def image(self) -> Iterator[None]:
        with self._condition:
            self._image_waiters += 1
            try:
                while self._active_images or self._active_background:
                    self._condition.wait()
                self._active_images += 1
            finally:
                self._image_waiters -= 1
                self._condition.notify_all()
        try:
            yield
        finally:
            with self._condition:
                self._active_images -= 1
                self._condition.notify_all()

    @contextmanager
    def background(self) -> Iterator[None]:
        with self._condition:
            while self._image_waiters or self._active_images:
                self._condition.wait()
            self._active_background += 1
        try:
            yield
        finally:
            with self._condition:
                self._active_background -= 1
                self._condition.notify_all()

    def status(self) -> dict[str, int]:
        with self._condition:
            return {
                "queued_images": self._image_waiters,
                "active_images": self._active_images,
                "active_background_gpu_jobs": self._active_background,
            }


class GpuSampler:
    """Capture bounded interval samples for one request without logging content."""

    def __init__(self, capture: Callable[[], dict[str, Any]], interval_seconds: float = 0.5) -> None:
        self.capture = capture
        self.interval_seconds = interval_seconds
        self.samples: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _capture(self) -> None:
        try:
            sample = self.capture()
        except Exception:
            return
        if isinstance(sample, dict) and sample.get("available"):
            self.samples.append(sample)

    def _run(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            self._capture()

    def __enter__(self) -> "GpuSampler":
        self._capture()
        self._thread = threading.Thread(target=self._run, name="atom-gpu-sampler", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=max(2.0, self.interval_seconds * 2))
        self._capture()
