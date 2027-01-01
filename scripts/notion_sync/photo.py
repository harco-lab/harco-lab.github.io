"""대표 사진: 노션에서 받은 파일을 저장소 규칙(README: 긴 변 2400px, JPEG 2MB, PNG 2.5MB)에 맞춘다."""
import hashlib
import io

from PIL import Image, ImageOps, UnidentifiedImageError

EDGE = 2400
LIMIT = {"png": 2_400_000, "jpg": 1_900_000}


def digest(data):
    return hashlib.sha256(data).hexdigest()[:16]


def prepare(data):
    """(파일 내용, 확장자). 규칙에 맞으면 받은 그대로, 아니면 줄인다. 촬영 위치 같은 사진 속 정보는 뺀다."""
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("읽을 수 없는 사진 형식. PNG나 JPG로 올려 주세요") from None
    ext = {"PNG": "png", "JPEG": "jpg", "MPO": "jpg"}.get(im.format)
    if not ext:
        raise ValueError(f"{im.format} 형식은 쓰지 않음. PNG나 JPG로 올려 주세요")
    if im.format != "MPO" and not im.getexif() and max(im.size) <= EDGE and len(data) <= LIMIT[ext]:
        return data, ext
    im = ImageOps.exif_transpose(im)
    if ext == "jpg":
        im = im.convert("RGB")
    im.info.pop("exif", None)
    edge = min(EDGE, max(im.size))
    while True:
        small = im.copy()
        small.thumbnail((edge, edge), Image.LANCZOS)
        buf = io.BytesIO()
        icc = {"icc_profile": im.info["icc_profile"]} if im.info.get("icc_profile") else {}
        small.save(buf, "PNG" if ext == "png" else "JPEG", optimize=True, **({"quality": 88} if ext == "jpg" else {}), **icc)
        if buf.tell() <= LIMIT[ext]:
            return buf.getvalue(), ext
        edge = int(edge * 0.85)
