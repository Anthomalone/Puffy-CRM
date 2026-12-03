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
