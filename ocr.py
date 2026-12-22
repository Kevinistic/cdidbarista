"""Text recognition with the OCR engine built into Windows (Windows.Media.Ocr)."""
from concurrent.futures import ThreadPoolExecutor

import cv2
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import Buffer

# English reads the Indonesian UI text fine, and Windows may offer no Indonesian OCR pack.
OCR_LANGUAGES = ("en-US", "en")

_engine = None
# Waiting for a WinRT result is not allowed on the thread that runs the Tk overlay, so a worker does it.
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr")


class OcrUnavailable(RuntimeError):
    """Windows has no English OCR pack installed."""


def load():
    """Create the OCR engine (once). Raises OcrUnavailable with install steps if the pack is missing."""
    global _engine
    if _engine is None:
        for tag in OCR_LANGUAGES:
            _engine = OcrEngine.try_create_from_language(Language(tag))
            if _engine is not None:
                break
        else:
            raise OcrUnavailable(
                "Windows' English text recognition (OCR) is not installed.\n"
                "Open PowerShell as administrator, run this, then start the bot again:\n"
                '  Add-WindowsCapability -Online -Name "Language.OCR~~~en-US~0.0.1.0"'
            )
    return _engine


def _recognize(engine, bitmap):
    return engine.recognize_async(bitmap).get().text


def read_text(bgra, scale=1):
    """Text found in a BGRA screenshot, in reading order ('' if none). `scale` upscales it first."""
    gray = cv2.cvtColor(bgra, cv2.COLOR_BGRA2GRAY)
    if scale != 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    height, width = gray.shape
    buffer = Buffer(gray.size)
    buffer.length = gray.size
    memoryview(buffer)[:] = gray.tobytes()
    bitmap = SoftwareBitmap.create_copy_from_buffer(buffer, BitmapPixelFormat.GRAY8, width, height)
    return _worker.submit(_recognize, load(), bitmap).result()
