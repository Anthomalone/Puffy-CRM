"""A code-side sharpness check, so a very blurry receipt goes to a person even if the model sounds sure."""
import hashlib
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

# Calibrated on the sample receipts: sharp receipts score 1600 to 2400, the blurry ones about 290.
MIN_EDGE_VARIANCE = 800.0


def edge_variance(path) -> float:
    """How much edge detail the image has (low means blurry)."""
    with Image.open(Path(path)) as img:
        gray = img.convert("L").filter(ImageFilter.FIND_EDGES)
        return ImageStat.Stat(gray).var[0]


def is_sharp(path) -> bool:
    return edge_variance(path) >= MIN_EDGE_VARIANCE


def file_sha256(path) -> str:
    """Fingerprint of the exact image file, so a reading can be tied to the image it was made from."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


ATTACHMENT_FOLDERS = ("receipts", "extra")
ATTACHMENT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024


def resolve_attachment(data_dir, relative):
    """The one place that turns a saved attachment path into a file: it must stay inside the receipt
    folders, be a PNG or JPEG and be at most 10 MB. Anything else gives None (treated as unreadable)."""
    if not relative or not isinstance(relative, str):
        return None
    base = Path(data_dir).resolve()
    try:
        path = (base / relative).resolve()
    except (OSError, RuntimeError):
        return None
    allowed = [(base / folder).resolve() for folder in ATTACHMENT_FOLDERS]
    if not any(path.parent == folder for folder in allowed):
        return None
    if path.suffix.lower() not in ATTACHMENT_TYPES or not path.is_file():
        return None
    if path.stat().st_size > MAX_ATTACHMENT_BYTES:
        return None
    return path
