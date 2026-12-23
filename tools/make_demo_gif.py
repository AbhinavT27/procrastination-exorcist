#!/usr/bin/env python3
"""Build assets/demo.gif from the real demo run (samples/scholarship-essay.txt -> tests/runs/demo.md). Needs Pillow.
Run it only after tests/runs/demo.md exists."""
import re
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, PAD = 900, 560, 26
BG, INK, HEAD, ACCENT, GREEN, MUTED = (250, 247, 252), (32, 28, 38), (74, 40, 112), (176, 92, 24), (22, 110, 70), (116, 110, 124)
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
f, fb, fh, fs, fm = (ImageFont.truetype(SANS, 17), ImageFont.truetype(BOLD, 17), ImageFont.truetype(BOLD, 24),
                     ImageFont.truetype(SANS, 14), ImageFont.truetype(MONO, 16))
PILL = "Procrastination Exorcist  |  dreaded task in, first 2 minutes out"
FOOT = "Made-up sample data. Real run of the skill."


def clean(s):
    s = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", s)
    return s.replace("**", "").replace("*", "").replace("`", "").replace("> ", "").strip()


def base(title):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 46], fill=HEAD)
    d.text((PAD, 12), PILL, font=fb, fill=(255, 255, 255))
    if title:
        d.text((PAD, 60), title, font=fh, fill=HEAD)
    return im, d


def text_frame(title, lines, mono=False):
    im, d = base(title)
    y = 102
    for color, bold, text in lines:
        for i, part in enumerate(textwrap.wrap(clean(text), 80 if not mono else 86) or [""]):
            if y > H - 50:
                break
            d.text((PAD, y), part, font=fm if mono else (fb if bold and i == 0 else f), fill=color)
            y += 22
        y += 4
    d.text((PAD, H - 28), FOOT, font=fs, fill=MUTED)
    return im


def section(run, emoji):
    m = re.search(rf"^#+\s*{emoji}\ufe0f?[^\n]*\n(.*?)(?=^#+\s|\Z)", run, re.S | re.M)
    return [l for l in (m.group(1).strip().splitlines() if m else []) if l.strip() and not re.match(r"^\|?\s*-{3}", l)]


def main():
    run = (ROOT / "tests" / "runs" / "demo.md").read_text()
    sample = [l for l in (ROOT / "samples" / "scholarship-essay.txt").read_text().splitlines() if l.strip() and not l.startswith("#")]
    frames = [text_frame("The task you keep not doing", [(INK, False, l) for l in sample] +
                         [(MUTED, False, ""), (ACCENT, True, "\"exorcise this\"")])]
    dur = [4200]
    frames.append(text_frame("The demon", [(ACCENT if i == 0 else INK, i == 0, l) for i, l in enumerate(section(run, "🕯"))])); dur.append(6500)
    frames.append(text_frame("Your 10-minute starter", [(GREEN if "First action" in l else INK, "First action" in l, l) for l in section(run, "⏱")])); dur.append(7000)
    ci = [re.sub(r"\s*\|\s*", "   ", l.strip().strip("|")) for l in section(run, "📅") if l.startswith("|")][1:]
    frames.append(text_frame("Check-ins (never 11 PM - 7 AM)", [(INK, False, l) for l in ci])); dur.append(6500)
    out = ROOT / "assets" / "demo.gif"
    out.parent.mkdir(exist_ok=True)
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=dur, loop=0, optimize=True)
    frames[2].save(ROOT / "assets" / "demo-starter-frame.png")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
