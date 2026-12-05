"""Grid output preserves pixel coordinates and protects the source image."""
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from annotate_screenshot import annotate_screenshot


def test_grid_keeps_dimensions_and_original_unchanged(tmp_path):
    source, output = tmp_path / "source.png", tmp_path / "grid.png"
    Image.new("RGB", (240, 180), "white").save(source)
    before = source.read_bytes()
    assert annotate_screenshot(source, output, spacing=50) == (240, 180)
    assert source.read_bytes() == before
    with Image.open(output) as result:
        assert result.size == (240, 180)
        assert result.getpixel((100, 90)) != (255, 255, 255)
        assert result.getpixel((125, 125)) == (255, 255, 255)


def test_grid_rejects_in_place_output(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (10, 10), "white").save(source)
    original = source.read_bytes()
    with pytest.raises(ValueError, match="differ"):
        annotate_screenshot(source, source)
    assert source.read_bytes() == original


@pytest.mark.parametrize("spacing", [0, 24, -1, True])
def test_grid_rejects_invalid_spacing(tmp_path, spacing):
    with pytest.raises(ValueError, match="spacing"):
        annotate_screenshot(tmp_path / "absent.png", tmp_path / "out.png", spacing=spacing)


def test_grid_box_cropping_preserves_coordinates(tmp_path):
    source, output = tmp_path / "source.png", tmp_path / "crop_grid.png"
    Image.new("RGB", (500, 400), "white").save(source)
    # Box from (100, 150) to (300, 350)
    w, h = annotate_screenshot(source, output, spacing=50, box=(100, 150, 300, 350))
    assert (w, h) == (200, 200)
    with Image.open(output) as result:
        assert result.size == (200, 200)
        # In original coords, (150, 200) is divisible by 50, so local (50, 50) has a grid intersection
        assert result.getpixel((50, 50)) != (255, 255, 255)


@pytest.mark.parametrize("invalid_box", [
    (100, 100),
    (100, 100, 50, 200),  # left >= right
    (100, 100, 200, 50),  # top >= bottom
    (-10, 0, 100, 100),   # negative
    (0, 0, 600, 400),     # exceeds width
])
def test_grid_rejects_invalid_box(tmp_path, invalid_box):
    source, output = tmp_path / "source.png", tmp_path / "out.png"
    Image.new("RGB", (500, 400), "white").save(source)
    with pytest.raises(ValueError, match="[Bb]ox"):
        annotate_screenshot(source, output, box=invalid_box)

