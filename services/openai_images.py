import base64
import os
from io import BytesIO
from typing import Optional
from openai import OpenAI

OPENAI_IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "dall-e-3")
OPENAI_IMAGE_SIZE = os.getenv("OPENAI_IMAGE_SIZE", "1024x1024")
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def generate_image_b64(prompt: str,
                       model: Optional[str] = None,
                       size: Optional[str] = None) -> bytes:
    """
    Returns raw image bytes decoded from base64.
    """
    model = model or OPENAI_IMAGE_MODEL
    size = size or OPENAI_IMAGE_SIZE
    resp = client.images.generate(
        model=model,
        prompt=prompt,
        size=size,
        response_format="b64_json",
    )
    b64 = resp.data[0].b64_json
    return base64.b64decode(b64)

def edit_image_b64(prompt: str,
                   image_bytes: bytes,
                   mask_bytes: Optional[bytes] = None,
                   model: Optional[str] = None,
                   size: Optional[str] = None) -> bytes:
    """
    Returns raw image bytes decoded from base64.
    """
    model = model or OPENAI_IMAGE_MODEL
    size = size or OPENAI_IMAGE_SIZE

    from io import BytesIO
    base_f = BytesIO(image_bytes); base_f.name = "image.png"
    mask_f = None
    if mask_bytes:
        mask_f = BytesIO(mask_bytes); mask_f.name = "mask.png"

    if mask_f:
        resp = client.images.edits(
            model=model,
            prompt=prompt,
            image=base_f,
            mask=mask_f,
            size=size,
            response_format="b64_json",
        )
    else:
        resp = client.images.edits(
            model=model,
            prompt=prompt,
            image=base_f,
            size=size,
            response_format="b64_json",
        )
    b64 = resp.data[0].b64_json
    return base64.b64decode(b64)
