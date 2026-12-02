"""Optional media processing with Pillow and ffmpeg.

Both tools are optional. Callers check :func:`has_pillow` / :func:`has_ffmpeg`
and report a missing dependency instead of failing. Pillow work runs in a
worker thread; ffmpeg runs as a subprocess with a timeout, so the event loop
never blocks.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import io
import shutil
import tempfile
from pathlib import Path

__all__ = [
    "AUDIO_FORMATS",
    "IMAGE_FORMATS",
    "VIDEO_FORMATS",
    "MediaToolError",
    "compress_image",
    "convert_image",
    "ffmpeg_convert",
    "has_ffmpeg",
    "has_pillow",
    "has_qrcode",
    "image_info",
    "make_qr",
]

IMAGE_FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "bmp": "BMP", "gif": "GIF"}
AUDIO_FORMATS = ("mp3", "ogg", "wav", "m4a", "flac")
VIDEO_FORMATS = ("mp4", "mkv", "webm", "mov")
FFMPEG_TIMEOUT = 300.0


class MediaToolError(Exception):
    """A conversion failed."""


def has_pillow() -> bool:
    """Whether Pillow is installed."""
    return importlib.util.find_spec("PIL") is not None


def has_ffmpeg() -> bool:
    """Whether an ``ffmpeg`` executable is on ``PATH``."""
    return shutil.which("ffmpeg") is not None


def has_qrcode() -> bool:
    """Whether the ``qrcode`` package is installed."""
    return importlib.util.find_spec("qrcode") is not None


def _open_image(data: bytes) -> object:
    from PIL import Image

    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception as error:
        raise MediaToolError(f"not an image: {type(error).__name__}") from error
    return image


def _compress(data: bytes, quality: int, max_side: int) -> bytes:
    from PIL import Image

    image = _open_image(data)
    assert isinstance(image, Image.Image)
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    image.thumbnail((max_side, max_side))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


async def compress_image(data: bytes, quality: int = 70, max_side: int = 1600) -> bytes:
    """Re-encode an image as JPEG with the given quality and size bound."""
    return await asyncio.to_thread(_compress, data, quality, max_side)


def _convert(data: bytes, target: str) -> bytes:
    from PIL import Image

    image = _open_image(data)
    assert isinstance(image, Image.Image)
    pil_format = IMAGE_FORMATS[target]
    if pil_format == "JPEG" and image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    out = io.BytesIO()
    image.save(out, format=pil_format)
    return out.getvalue()


async def convert_image(data: bytes, target: str) -> bytes:
    """Convert an image to ``target`` (a key of :data:`IMAGE_FORMATS`)."""
    if target not in IMAGE_FORMATS:
        raise MediaToolError(f"unsupported image format {target}")
    return await asyncio.to_thread(_convert, data, target)


def _info(data: bytes) -> dict[str, object]:
    from PIL import Image

    image = _open_image(data)
    assert isinstance(image, Image.Image)
    frames = int(getattr(image, "n_frames", 1))
    duration = image.info.get("duration")
    return {
        "format": image.format,
        "width": image.width,
        "height": image.height,
        "mode": image.mode,
        "frames": frames,
        "frame_ms": duration,
    }


async def image_info(data: bytes) -> dict[str, object]:
    """Format, size, mode and frame count of an image."""
    return await asyncio.to_thread(_info, data)


def _qr(text: str) -> bytes:
    import qrcode

    image = qrcode.make(text)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


async def make_qr(text: str) -> bytes:
    """PNG QR code of ``text``."""
    return await asyncio.to_thread(_qr, text)


async def ffmpeg_convert(
    data: bytes, source_suffix: str, target: str, work_dir: Path, audio_only: bool = False
) -> bytes:
    """Convert media with ffmpeg; ``audio_only`` drops the video stream.

    Raises:
        MediaToolError: ffmpeg is missing, failed, or timed out.
    """
    executable = shutil.which("ffmpeg")
    if executable is None:
        raise MediaToolError("ffmpeg is not installed")
    await asyncio.to_thread(work_dir.mkdir, parents=True, exist_ok=True)
    directory = Path(await asyncio.to_thread(tempfile.mkdtemp, dir=work_dir))
    source = directory / f"input{source_suffix or '.bin'}"
    output = directory / f"output.{target}"
    try:
        await asyncio.to_thread(source.write_bytes, data)
        args = [executable, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source)]
        if audio_only:
            args.append("-vn")
        args.append(str(output))
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
        )
        try:
            _, stderr = await asyncio.wait_for(process.communicate(), FFMPEG_TIMEOUT)
        except asyncio.TimeoutError as error:
            process.kill()
            with contextlib.suppress(Exception):
                await process.wait()
            raise MediaToolError("ffmpeg timed out") from error
        if process.returncode != 0:
            message = stderr.decode("utf-8", errors="replace").strip().splitlines()
            raise MediaToolError(message[-1][:200] if message else f"ffmpeg exit {process.returncode}")
        return await asyncio.to_thread(output.read_bytes)
    finally:
        await asyncio.to_thread(shutil.rmtree, directory, True)
