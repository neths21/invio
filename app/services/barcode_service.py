# app/services/barcode_service.py

import base64
import binascii
from io import BytesIO
from PIL import Image

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}

# Refuse decompression bombs instead of just warning about them
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


def decode_base64_image(data_url: str) -> Image.Image:
    """
    Given an image data URL (e.g. "data:image/png;base64,...."), return a verified PIL Image.
    Only PNG/JPEG/WEBP under 5 MB are accepted; anything else is rejected.
    """
    try:
        header, encoded = data_url.split(",", 1)
    except ValueError:
        raise ValueError("Invalid data URI format for barcode image")

    if not header.startswith("data:image/") or ";base64" not in header:
        raise ValueError("Barcode image must be a base64 image")
    if len(encoded) > MAX_IMAGE_BYTES * 4 // 3 + 4:
        raise ValueError("Barcode image is too large")

    try:
        raw = base64.b64decode(encoded, validate=True)
        probe = Image.open(BytesIO(raw))
        if probe.format not in ALLOWED_FORMATS:
            raise ValueError("Unsupported image type")
        probe.verify()                      # catches truncated / malformed files
        return Image.open(BytesIO(raw))     # verify() consumes the image, so reopen
    except (binascii.Error, OSError, Image.DecompressionBombError, SyntaxError):
        raise ValueError("The file is not a valid image")


def extract_barcode_text_from_pil_image(pil_img: Image.Image) -> str | None:
    """
    Run pyzbar.decode on the given PIL image. If a barcode is found,
    return its text (as a string). Otherwise return None.
    """
    try:
        # Imported here because pyzbar needs the native zbar library, which some hosts (e.g. Vercel)
        # don't have. Importing it at module level would stop the whole app from starting.
        from pyzbar.pyzbar import decode
    except (ImportError, OSError):
        raise ValueError("Barcode scanning isn't available on this server. Type the SKU instead.")
    barcodes = decode(pil_img)
    if not barcodes:
        return None

    barcode_bytes = barcodes[0].data
    try:
        text = barcode_bytes.decode("utf-8")
    except Exception:
        text = barcode_bytes.decode("latin1", errors="ignore")
    return text[:50]    # SKU column limit


def decode_dataurl_to_barcode_text(data_url: str) -> str | None:
    """
    Convenience wrapper: take a data URL, convert to PIL, then decode.
    Returns the decoded text if successful, or None if no barcode was found.
    """
    pil_img = decode_base64_image(data_url)   # raises ValueError with a safe message
    return extract_barcode_text_from_pil_image(pil_img)
