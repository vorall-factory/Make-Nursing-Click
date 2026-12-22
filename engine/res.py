"""Video resolution - owner rule (Dec 22 2026): every picture crystal clear, even full screen on a 55-inch TV.

Everything is LAID OUT in design units (1920 x 1080, the numbers used all through the drawing code) and DRAWN
at the real pixel size:
  OUTPUT  the finished video, 2560 x 1440 (1440p - YouTube also gives 1440p its sharper compression).
          Cards, captions, speech bubbles and the question card are drawn straight at this size.
  WORLD   rooms, people, close-ups and pictures are drawn HEADROOM larger still, so every camera zoom/drift only
          ever SHRINKS them into the output frame - a picture is never stretched (that is what looked soft).
"""
DESIGN_W, DESIGN_H = 1920, 1080
OUT_W, OUT_H = 2560, 1440
OUTPUT = OUT_W / DESIGN_W                   # 4/3
HEADROOM = 1.16                             # the biggest camera zoom in the show is 1.155
WORLD = OUTPUT * HEADROOM
WORLD_W, WORLD_H = round(DESIGN_W * WORLD), round(DESIGN_H * WORLD)


def px(v: float, k: float) -> int:
    """Design units -> pixels at scale k."""
    return int(round(v * k))
