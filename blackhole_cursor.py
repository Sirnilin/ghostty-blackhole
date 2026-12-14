"""Cursor channel shared by the Claude Code and Codex CLI bridges."""

# Accretion-disk amber. The high nibbles are the shader's 12-bit signature —
# keep in sync with TOKEN_BASE_HI in blackhole.glsl.
CURSOR_BASE = (0xF0, 0xB0, 0x00)


def cursor_color(level):
    """Encode the level into the cursor color via OSC 12. The shader trusts a
    color only when the base nibbles and a 4-bit checksum line up (16 bits),
    so a theme's own cursor color can't accidentally drive the hole.
    Negative level -> OSC 112 resets the cursor color to the theme's own,
    which the shader reads as "no session"."""
    if level < 0.0:
        return b"\033]112\007"
    fill = max(0, min(250, int(round(level * 250.0))))
    hi, lo = fill >> 4, fill & 0xF
    rgb = (CURSOR_BASE[0] | (hi ^ lo ^ 0x5),
           CURSOR_BASE[1] | hi,
           CURSOR_BASE[2] | lo)
    return b"\033]12;#%02x%02x%02x\007" % rgb
