#!/usr/bin/env python3
"""Generate PNG icons from SVG assets for TTS repo.

This script renders the speak-aloud.svg icon into multiple PNG sizes
for different UI contexts (toolbars, taskbars, menus, etc.).
"""
import os
import sys
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtCore import QByteArray, QSize
from PyQt6.QtGui import QImage, QPainter, QColor


def render_svg_to_png(svg_path: str, png_path: str, size: int = 48):
    """Render SVG to PNG using QSvgRenderer."""
    svg_data = open(svg_path, 'rb').read()
    renderer = QSvgRenderer(QByteArray(svg_data))
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))  # transparent background
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p)
    p.end()
    img.save(png_path)
    print(f"Rendered {svg_path} -> {png_path} ({size}x{size})")


def main():
    # TTS speak-aloud.svg -> assets/speak-aloud-*.png
    repo_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    svg_path = os.path.join(repo_dir, 'assets', 'speak-aloud.svg')

    if not os.path.exists(svg_path):
        print(f"Error: SVG not found at {svg_path}", file=sys.stderr)
        sys.exit(1)

    # Generate multiple sizes for different UI contexts
    sizes = [16, 32, 48, 64, 128, 256]

    for size in sizes:
        png_path = os.path.join(repo_dir, 'assets', f'speak-aloud-{size}x{size}.png')
        render_svg_to_png(svg_path, png_path, size=size)

    # Also create the default 48x48 as speak-aloud.png for backward compatibility
    default_png_path = os.path.join(repo_dir, 'assets', 'speak-aloud.png')
    render_svg_to_png(svg_path, default_png_path, size=48)

    print(f"\nAll PNG icons generated successfully")


if __name__ == '__main__':
    main()