"""
Utility to generate simple test product images for the Vision demo.
Uses only Pillow — no external assets required.
"""

from __future__ import annotations

from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
    _PILLOW_AVAILABLE = True
except ImportError:
    _PILLOW_AVAILABLE = False

_ASSETS_DIR = Path(__file__).parent / "test_assets"


def create_test_product_images() -> dict[str, Path]:
    """
    Generate a set of simple labelled product images for demo purposes.

    Each image is a coloured rectangle with the product name in text.
    Returns a dict mapping product key → saved image path.

    Returns:
        Dict of {product_key: Path} for each generated image.
    """
    if not _PILLOW_AVAILABLE:
        return {}

    _ASSETS_DIR.mkdir(exist_ok=True)

    products = [
        ("white_tshirt",   "White T-Shirt",  (240, 240, 240), (50, 50, 50)),
        ("black_tshirt",   "Black T-Shirt",  (30,  30,  30),  (220, 220, 220)),
        ("blue_jeans",     "Blue Jeans",     (60,  100, 170), (255, 255, 255)),
        ("sports_shoes",   "Sports Shoes",   (200, 80,  40),  (255, 255, 255)),
        ("black_abaya",    "Black Abaya",    (20,  20,  20),  (200, 200, 200)),
        ("oud_perfume",    "Oud Perfume",    (120, 80,  20),  (255, 240, 200)),
    ]

    paths: dict[str, Path] = {}
    for key, label, bg_color, text_color in products:
        img_path = _ASSETS_DIR / f"{key}.png"
        if not img_path.exists():
            img = Image.new("RGB", (300, 300), color=bg_color)
            draw = ImageDraw.Draw(img)

            # Draw a simple product silhouette (just text for demo purposes)
            # Center the text
            text_lines = label.split()
            y_start = 120
            for line in text_lines:
                # Use default font (no TTF needed)
                bbox = draw.textbbox((0, 0), line)
                text_w = bbox[2] - bbox[0]
                x = (300 - text_w) // 2
                draw.text((x, y_start), line, fill=text_color)
                y_start += 25

            # Add a simple border
            draw.rectangle([10, 10, 289, 289], outline=text_color, width=3)

            img.save(str(img_path))

        paths[key] = img_path

    return paths


def get_demo_image(product_key: str = "white_tshirt") -> Path | None:
    """
    Return the path to a demo test image, generating it if needed.

    Args:
        product_key: Key of the product image to retrieve.

    Returns:
        Path to the image file, or None if Pillow is unavailable.
    """
    images = create_test_product_images()
    return images.get(product_key)
