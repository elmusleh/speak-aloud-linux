#!/usr/bin/env python3
"""Generate PNG icons from SVG assets for TTS repo."""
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

if __name__ == '__main__':
    # TTS speak-aloud.svg -> assets/speak-aloud.png
    repo_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    svg_path = os.path.join(repo_dir, 'assets', 'speak-aloud.svg')
    png_path = os.path.join(repo_dir, 'assets', 'speak-aloud.png')
    render_svg_to_png(svg_path, png_path, size=48)
    print(f"Created {png_path}")