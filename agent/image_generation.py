"""Deterministic placeholder image links for static website previews."""

import re

from langchain.tools import tool
from pydantic import BaseModel, Field


class ImageInfo(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        description="Short descriptive image name used to create its stable seed.",
    )
    alt: str = Field(
        ...,
        min_length=1,
        description="Accessible alternative text for this image.",
    )
    width: int = Field(default=800, ge=1, le=4096)
    height: int = Field(default=600, ge=1, le=4096)


class ImageGenerationInput(BaseModel):
    images: list[ImageInfo] = Field(
        ...,
        min_length=1,
        max_length=4,
        description="Up to 4 images needed by the website page.",
    )


def _image_seed(name: str) -> str:
    seed = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return seed or "website-image"


def fake_image_generation_agent(
    images: list[ImageInfo],
) -> dict[str, list[dict[str, str]]]:
    """Return stable Picsum URLs using each image name as its seed."""
    return {
        "images": [
            {
                "name": image.name,
                "alt": image.alt,
                "url": (
                    f"https://picsum.photos/seed/{_image_seed(image.name)}/"
                    f"{image.width}/{image.height}"
                ),
            }
            for image in images
        ]
    }


fake_image_generation_tool = tool(
    "fake_image_generation_agent",
    args_schema=ImageGenerationInput,
)(fake_image_generation_agent)
