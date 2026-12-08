"""Génère les icônes PNG de l'application web (sans dépendance d'image : numpy + zlib)."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent.parent / "musicbot" / "web" / "icons"


def write_png(path: Path, rgb: np.ndarray) -> None:
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].astype(np.uint8).tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    path.write_bytes(png)


def hex_rgb(h: str) -> np.ndarray:
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], dtype=float)


def icon(size: int, inner: float) -> np.ndarray:
    """Dégradé violet -> cyan, 5 barres d'égaliseur blanches arrondies ; `inner` = zone utile (maskable)."""
    ss = 3   # suréchantillonnage pour des bords lisses
    n = size * ss
    y, x = np.mgrid[0:n, 0:n] / n
    t = np.clip((x * 0.55 + (1 - y) * 0.45), 0, 1)[..., None]
    c1, c2, c3 = hex_rgb("#4c1d95"), hex_rgb("#7c3aed"), hex_rgb("#22d3ee")
    bg = np.where(t < 0.5, c1 + (c2 - c1) * (t / 0.5), c2 + (c3 - c2) * ((t - 0.5) / 0.5))
    glow = np.exp(-(((x - 0.3) ** 2 + (y - 0.25) ** 2) / 0.08))[..., None]
    img = bg * (1 - 0.25 * glow) + 255 * 0.25 * glow
    heights = (0.36, 0.62, 0.9, 0.55, 0.3)
    bar_w = inner * 0.1
    gap = inner * 0.055
    total = len(heights) * bar_w + (len(heights) - 1) * gap
    x0 = 0.5 - total / 2
    mask = np.zeros((n, n))
    for i, hgt in enumerate(heights):
        cx = x0 + i * (bar_w + gap) + bar_w / 2
        half_h = inner * 0.5 * hgt / 2 * 1.4
        r = bar_w / 2
        # rectangle à bouts arrondis (capsule verticale)
        dy = np.maximum(np.abs(y - 0.5) - (half_h - r), 0)
        dist = np.sqrt((x - cx) ** 2 + dy ** 2)
        mask = np.maximum(mask, np.clip((r - dist) * n, 0, 1))
    img = img * (1 - mask[..., None]) + 255 * mask[..., None]
    img = img.reshape(size, ss, size, ss, 3).mean(axis=(1, 3))
    return np.clip(img, 0, 255)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    write_png(OUT / "icon-192.png", icon(192, 0.8))
    write_png(OUT / "icon-512.png", icon(512, 0.8))
    write_png(OUT / "icon-maskable-512.png", icon(512, 0.62))
    write_png(OUT / "apple-touch-icon.png", icon(180, 0.78))
    print("icônes écrites dans", OUT)


if __name__ == "__main__":
    main()
