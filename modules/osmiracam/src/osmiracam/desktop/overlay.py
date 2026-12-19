"""Overlays of one window, drawn by mpv above the picture (osd-overlay, ASS
events), never burnt into it (ADR 0034): the same look as osmiracam-player
(player/src/osd.c), on a 1920x1080 frame mpv scales to the window.

- tally: a 14 px border, red for PGM, green for PVW;
- UMD: a 600x70 strip centred at the bottom, translucent black when the
  tally is off, in the tally colour otherwise;
- NO SIGNAL: a translucent box in the middle.
"""

RES_X = 1920
RES_Y = 1080
BORDER = 14
UMD_W, UMD_H, UMD_GAP = 600, 70, 24
UMD_FONT_SIZE = 46
NOSIG_W, NOSIG_H = 560, 130
NOSIG_FONT_SIZE = 80
NOSIG_ALPHA = 0.65
# Width of one character in a bold sans font, in font sizes (to shrink a long
# UMD text into its strip, as the player does).
CHAR_WIDTH = 0.62

# ASS colours are &HBBGGRR&, the same values as the player.
TALLY_COLOURS = {"pgm": "&H0000E0&", "pvw": "&H00B000&"}
BLACK = "&H000000&"
WHITE = "&HFFFFFF&"


def _alpha(opacity: float) -> str:
    """ASS alpha: 00 is opaque, FF transparent."""
    opacity = min(1.0, max(0.0, opacity))
    return f"&H{round((1 - opacity) * 255):02X}&"


def _box(x: int, y: int, w: int, h: int, colour: str, alpha: str = "&H00&") -> str:
    return (
        f"{{\\an7\\pos(0,0)\\bord0\\shad0\\1c{colour}\\1a{alpha}\\p1}}"
        f"m {x} {y} l {x + w} {y} {x + w} {y + h} {x} {y + h}{{\\p0}}"
    )


def _text(text: str, x: int, y: int, size: float, max_w: int, font: str) -> str:
    fit = max_w / (CHAR_WIDTH * len(text)) if text else size
    size = round(min(size, fit), 1)
    return (
        f"{{\\an5\\pos({x},{y})\\q2\\bord0\\shad0\\fn{font}\\b1\\fs{size}"
        f"\\1c{WHITE}\\1a&H00&}}{escape(text)}"
    )


def escape(text: str) -> str:
    """The text shown as typed: no ASS tag nor line break in it."""
    text = " ".join(text.splitlines())
    # A backslash followed by a word joiner is no longer an escape.
    return text.replace("\\", "\\\u2060").replace("{", "\\{").replace("}", "\\}")


def render(tally: str, label: str, no_signal: bool, umd_off_alpha: float, font: str) -> str:
    """The ASS events of the overlay (one per line)."""
    events = []
    colour = TALLY_COLOURS.get(tally)
    if colour is not None:
        events += [
            _box(0, 0, RES_X, BORDER, colour),
            _box(0, RES_Y - BORDER, RES_X, BORDER, colour),
            _box(0, BORDER, BORDER, RES_Y - 2 * BORDER, colour),
            _box(RES_X - BORDER, BORDER, BORDER, RES_Y - 2 * BORDER, colour),
        ]
    ux = (RES_X - UMD_W) // 2
    uy = RES_Y - BORDER - UMD_GAP - UMD_H
    if colour is None:
        events.append(_box(ux, uy, UMD_W, UMD_H, BLACK, _alpha(umd_off_alpha)))
    else:
        events.append(_box(ux, uy, UMD_W, UMD_H, colour))
    if label:
        events.append(_text(label, RES_X // 2, uy + UMD_H // 2, UMD_FONT_SIZE, UMD_W - 20, font))
    if no_signal:
        nx, ny = (RES_X - NOSIG_W) // 2, (RES_Y - NOSIG_H) // 2
        events.append(_box(nx, ny, NOSIG_W, NOSIG_H, BLACK, _alpha(NOSIG_ALPHA)))
        events.append(
            _text("NO SIGNAL", RES_X // 2, RES_Y // 2, NOSIG_FONT_SIZE, NOSIG_W - 40, font)
        )
    return "\n".join(events)
