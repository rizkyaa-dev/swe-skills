"""Add a labeled, pixel-aligned grid to an existing window screenshot or cropped sub-region."""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def annotate_screenshot(
    source: str | Path,
    output: str | Path,
    *,
    spacing: int = 100,
    box: tuple[int, int, int, int] | None = None,
    mark_point: tuple[int, int] | None = None,
    mark_box: tuple[int, int, int, int] | None = None,
) -> tuple[int, int]:
    if type(spacing) is not int or spacing < 25:
        raise ValueError("Grid spacing must be an integer of at least 25 pixels")
    source, output = Path(source), Path(output)
    if source.resolve() == output.resolve():
        raise ValueError("Output must differ from the original screenshot")
    with Image.open(source) as original:
        full_base = original.convert("RGBA")
    full_width, full_height = full_base.size

    if box is not None:
        if (
            not isinstance(box, (tuple, list))
            or len(box) != 4
            or not all(type(v) is int for v in box)
        ):
            raise ValueError("Box must be a tuple of four integers: (left, top, right, bottom)")
        left, top, right, bottom = box
        if not (0 <= left < right <= full_width and 0 <= top < bottom <= full_height):
            raise ValueError(
                f"Box ({left}, {top}, {right}, {bottom}) is outside image bounds ({full_width}x{full_height})"
            )
        base = full_base.crop((left, top, right, bottom))
    else:
        left, top, right, bottom = 0, 0, full_width, full_height
        base = full_base

    width, height = base.size
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    try:
        font = ImageFont.truetype("arial.ttf", 14 if spacing < 50 else 16)
        label_font = ImageFont.truetype("arial.ttf", 12)
    except OSError:
        font = ImageFont.load_default()
        label_font = font

    # Draw vertical lines and label them with original window-relative X coordinates
    first_x = left - (left % spacing)
    if first_x < left:
        first_x += spacing
    label_step_x = spacing if spacing >= 50 else (spacing * 2)
    for orig_x in range(first_x, right, spacing):
        local_x = orig_x - left
        draw.line((local_x, 0, local_x, height - 1), fill=(0, 135, 255, 100), width=1)
        if orig_x % label_step_x == 0 or spacing >= 50:
            draw.text((local_x + 2, 2), str(orig_x), font=font, fill=(0, 60, 160, 255), stroke_width=2, stroke_fill="white")

    # Draw horizontal lines and label them with original window-relative Y coordinates
    first_y = top - (top % spacing)
    if first_y < top:
        first_y += spacing
    label_step_y = spacing if spacing >= 35 else (spacing * 2)
    for orig_y in range(first_y, bottom, spacing):
        local_y = orig_y - top
        draw.line((0, local_y, width - 1, local_y), fill=(0, 135, 255, 100), width=1)
        if orig_y % label_step_y == 0 or spacing >= 35:
            # Prevent overlap with top-left X labels
            label_y = local_y + 18 if local_y < 16 else local_y + 2
            draw.text((2, label_y), str(orig_y), font=font, fill=(0, 60, 160, 255), stroke_width=2, stroke_fill="white")

    # Draw mark_box if provided
    if mark_box is not None:
        mb_left, mb_top, mb_right, mb_bottom = mark_box
        # Convert to local coordinates
        l_x1 = max(0, mb_left - left)
        l_y1 = max(0, mb_top - top)
        l_x2 = min(width - 1, mb_right - left - 1)
        l_y2 = min(height - 1, mb_bottom - top - 1)
        if l_x1 <= l_x2 and l_y1 <= l_y2:
            draw.rectangle((l_x1, l_y1, l_x2, l_y2), outline=(230, 20, 20, 220), width=2)
            # Center cross
            cx = (mb_left + mb_right - 1) // 2 - left
            cy = (mb_top + mb_bottom - 1) // 2 - top
            if 0 <= cx < width and 0 <= cy < height:
                draw.line((cx - 6, cy, cx + 6, cy), fill=(255, 255, 255, 240), width=3)
                draw.line((cx - 6, cy, cx + 6, cy), fill=(230, 20, 20, 255), width=1)
                draw.line((cx, cy - 6, cx, cy + 6), fill=(255, 255, 255, 240), width=3)
                draw.line((cx, cy - 6, cx, cy + 6), fill=(230, 20, 20, 255), width=1)
                draw.text((cx + 8, cy - 10), f"({(mb_left + mb_right - 1) // 2}, {(mb_top + mb_bottom - 1) // 2})",
                          font=label_font, fill=(230, 20, 20, 255), stroke_width=2, stroke_fill="white")

    # Draw mark_point if provided
    if mark_point is not None:
        px, py = mark_point
        local_px = px - left
        local_py = py - top
        if 0 <= local_px < width and 0 <= local_py < height:
            # High-visibility target circle + crosshair
            r = 7
            draw.ellipse((local_px - r, local_py - r, local_px + r, local_py + r),
                         outline=(255, 255, 255, 255), width=3)
            draw.ellipse((local_px - r, local_py - r, local_px + r, local_py + r),
                         outline=(230, 20, 20, 255), width=2)
            draw.line((local_px - r - 4, local_py, local_px + r + 4, local_py), fill=(230, 20, 20, 255), width=2)
            draw.line((local_px, local_py - r - 4, local_px, local_py + r + 4), fill=(230, 20, 20, 255), width=2)
            draw.text((local_px + 10, local_py - 10), f"Target ({px}, {py})",
                      font=label_font, fill=(230, 20, 20, 255), stroke_width=2, stroke_fill="white")

    output.parent.mkdir(parents=True, exist_ok=True)
    Image.alpha_composite(base, overlay).convert("RGB").save(output)
    return width, height


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Input screenshot path")
    parser.add_argument("--out", required=True, help="Output annotated image path")
    parser.add_argument("--spacing", type=int, default=100, help="Grid interval in pixels (min 25)")
    parser.add_argument(
        "--box",
        type=int,
        nargs=4,
        metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
        help="Crop to sub-region while preserving original window-relative coordinate labels",
    )
    parser.add_argument(
        "--mark-point",
        type=int,
        nargs=2,
        metavar=("X", "Y"),
        help="Draw high-contrast target indicator at original coordinates (X, Y)",
    )
    parser.add_argument(
        "--mark-box",
        type=int,
        nargs=4,
        metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
        help="Draw bounding target box and midpoint indicator at (LEFT, TOP, RIGHT, BOTTOM)",
    )
    args = parser.parse_args()
    box_tuple = tuple(args.box) if args.box else None
    point_tuple = tuple(args.mark_point) if args.mark_point else None
    mark_box_tuple = tuple(args.mark_box) if args.mark_box else None
    try:
        width, height = annotate_screenshot(
            args.image,
            args.out,
            spacing=args.spacing,
            box=box_tuple,
            mark_point=point_tuple,
            mark_box=mark_box_tuple,
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")
    mode_desc = f"box {box_tuple} -> {width}x{height}" if box_tuple else f"{width}x{height}"
    extra = ""
    if point_tuple:
        extra += f" [target: {point_tuple}]"
    if mark_box_tuple:
        extra += f" [box: {mark_box_tuple}]"
    print(f"Annotated {mode_desc} screenshot at {args.spacing}-pixel intervals: {args.out}{extra}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
