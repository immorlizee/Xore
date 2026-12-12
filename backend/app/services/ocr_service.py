"""Process-wide singleton RapidOCR service with CUDA auto-detection and use_cls=False."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass
class OCRItem:
    text: str
    confidence: float
    center_x: int
    center_y: int
    box: list[list[int]]


class OCRService:
    """Thread-safe singleton wrapper around RapidOCR-ONNX (GPU-accelerated when available)."""

    _instance: OCRService | None = None
    _init_lock = threading.Lock()

    def __init__(self) -> None:
        self._engine: Any = None
        self._run_lock = threading.Lock()
        self.using_cuda = False
        self.active_provider = "CPUExecutionProvider"
        self.fallback_reason: str | None = None
        self.providers: list[str] = []

    @classmethod
    def instance(cls) -> OCRService:
        if cls._instance is None:
            with cls._init_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def _ensure_engine(self) -> Any:
        if self._engine is not None:
            return self._engine
        with self._run_lock:
            if self._engine is not None:
                return self._engine
            import onnxruntime as ort
            from rapidocr_onnxruntime import RapidOCR

            self.providers = list(ort.get_available_providers())
            has_cuda = "CUDAExecutionProvider" in self.providers
            if has_cuda:
                if hasattr(ort, "preload_dlls"):
                    try:
                        ort.preload_dlls(cuda=True, cudnn=True, msvc=True)
                    except Exception:
                        pass
                try:
                    eng = RapidOCR(
                        use_cls=False,
                        det_use_cuda=True,
                        rec_use_cuda=True,
                        cls_use_cuda=False,
                    )
                    # Verify whether RapidOCR actually kept CUDAExecutionProvider active
                    det_providers = getattr(getattr(eng, "text_det", None), "infer", None)
                    actual = (
                        det_providers.session.get_providers()
                        if det_providers is not None and hasattr(det_providers, "session")
                        else []
                    )
                    self._engine = eng
                    if "CUDAExecutionProvider" in actual:
                        self.using_cuda = True
                        self.active_provider = "CUDAExecutionProvider"
                        self.fallback_reason = None
                    else:
                        self.using_cuda = False
                        self.active_provider = "CPUExecutionProvider"
                        self.fallback_reason = (
                            "CUDA DLL/cuDNN 不匹配，已自动降级为 CPUExecutionProvider"
                        )
                    return self._engine
                except Exception as exc:
                    self.fallback_reason = f"CUDA 初始化失败 ({exc})，已自动降级为 CPU"

            self._engine = RapidOCR(
                use_cls=False,
                det_use_cuda=False,
                rec_use_cuda=False,
                cls_use_cuda=False,
            )
            self.using_cuda = False
            self.active_provider = "CPUExecutionProvider"
            if not has_cuda and self.fallback_reason is None:
                self.fallback_reason = "当前机器无 CUDA 环境，使用 CPUExecutionProvider"
            return self._engine

    def recognize_bytes(self, image_bytes: bytes) -> tuple[list[OCRItem], float]:
        """Run OCR on PNG/JPEG bytes and return `(items, elapsed_seconds)`."""
        engine = self._ensure_engine()
        t0 = time.perf_counter()
        with self._run_lock:
            result, _ = engine(image_bytes)
        elapsed = time.perf_counter() - t0

        items: list[OCRItem] = []
        for entry in result or []:
            box_raw, text, conf = entry
            box = [[int(p[0]), int(p[1])] for p in box_raw]
            cx = int(sum(p[0] for p in box) / 4)
            cy = int(sum(p[1] for p in box) / 4)
            items.append(
                OCRItem(
                    text=str(text),
                    confidence=float(conf),
                    center_x=cx,
                    center_y=cy,
                    box=box,
                )
            )
        return items, elapsed
