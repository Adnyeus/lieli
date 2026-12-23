"""Procedural OLED eyes on a 128x64 1-bit canvas. Uses the same primitives (rounded
rects, triangles, circles) and the SAME numbers as firmware/src/face.cpp, so what you
design here is what the SSD1306 will show."""
import math
import random

import pygame

W, H = 128, 64
WHITE, BLACK = (255, 255, 255), (0, 0, 0)

# name: (eye_w, eye_h, radius, dx, dy, lid)   lid: None | 'happy' | 'sad' | 'angry' | 'heart' | 'line'
FACES = {
    "neutral":   (36, 36, 8, 0, 0, None),
    "happy":     (36, 36, 8, 0, 0, "happy"),
    "calm":      (36, 14, 6, 0, 6, None),
    "sleepy":    (36, 4, 2, 0, 10, "line"),
    "concerned": (34, 32, 8, 0, 2, "sad"),
    "excited":   (42, 42, 12, 0, -2, "happy"),
    "love":      (36, 36, 8, 0, 0, "heart"),
    "listening": (30, 40, 10, 0, -3, None),
    "thinking":  (32, 28, 8, 8, -8, None),
    "offline":   (34, 30, 8, 0, 0, "sad"),
}
GAP = 16  # space between eyes


def _heart(s, cx, cy, size):
    r = size // 4
    pygame.draw.circle(s, WHITE, (cx - r, cy - r // 2), r)
    pygame.draw.circle(s, WHITE, (cx + r, cy - r // 2), r)
    pygame.draw.polygon(s, WHITE, [(cx - 2 * r, cy - r // 4), (cx + 2 * r, cy - r // 4), (cx, cy + int(1.6 * r))])


def draw(surface: pygame.Surface, face: str, t: float, blink: float = 0.0):
    """blink: 0 = open, 1 = closed."""
    w, h, r, dx, dy, lid = FACES.get(face, FACES["neutral"])
    surface.fill(BLACK)
    bob = int(round(math.sin(t * 2.0) * 1.5)) if face in ("happy", "excited", "love") else 0
    h_eff = max(2, int(h * (1 - blink))) if lid not in ("line", "heart") else h
    for side in (-1, 1):
        cx = W // 2 + side * (w // 2 + GAP // 2) + dx
        cy = H // 2 + dy + bob
        if lid == "heart":
            _heart(surface, cx, cy, w)
            continue
        rect = pygame.Rect(cx - w // 2, cy - h_eff // 2, w, h_eff)
        pygame.draw.rect(surface, WHITE, rect, border_radius=min(r, h_eff // 2))
        if lid == "happy":       # black circle eats the bottom -> smiling arcs (same as firmware)
            R = (w + 12) // 2
            pygame.draw.circle(surface, BLACK, (cx, cy - h_eff // 8 + R), R)
        elif lid in ("sad", "angry"):
            # sad: outer-top corner cut (droopy); angry: inner-top corner cut
            x_out, x_in = cx + side * (w // 2 + 1), cx - side * (w // 2 + 1)
            top = cy - h_eff // 2 - 1
            corner = x_out if lid == "sad" else x_in
            pygame.draw.polygon(surface, BLACK, [(x_out, top), (x_in, top), (corner, top + h_eff // 2)])


class Blinker:
    def __init__(self):
        self.next = random.uniform(2, 5)
        self.start = -1

    def value(self, t):
        if self.start < 0 and t >= self.next:
            self.start = t
        if self.start >= 0:
            p = (t - self.start) / 0.18
            if p >= 1:
                self.start, self.next = -1, t + random.uniform(2.5, 6)
                return 0.0
            return 1 - abs(2 * p - 1)
        return 0.0
