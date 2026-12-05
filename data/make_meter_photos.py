"""Generate synthetic meter-display test images + labels.csv for the reader accuracy check.

Owner: Samira. Build step 6. Fixed seed. These are drawings, not photos of real meters, so
there is no personal data; the "serial number" area is drawn already blacked out. Real photos
(serials blurred by hand) can be added to data/meter_photos/ with a line in labels.csv.

    python data/make_meter_photos.py
"""
from __future__ import annotations

import csv
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent / "meter_photos"
SEED = 2026
FONT_CANDIDATES = ["DejaVuSansMono-Bold.ttf", "DejaVuSans-Bold.ttf", "consolab.ttf", "arialbd.ttf", "Arial Bold.ttf"]

# (file, reading, difficulty): 'easy' clean, 'medium' tilt/blur/glare, 'hard' should be refused or confirmed
CASES = [
    ("demo1_18936.png", 18936, "easy"), ("demo1_18420.png", 18420, "easy"),
    ("m01.png", 4821, "easy"), ("m02.png", 30517, "easy"), ("m03.png", 12009, "medium"),
    ("m04.png", 27770, "medium"), ("m05.png", 9364, "medium"), ("m06.png", 15832, "medium"),
    ("m07.png", 21408, "medium"), ("m08.png", 33190, "easy"), ("m09.png", 7605, "hard"),
    ("m10.png", 25113, "hard"),
]


def font(size: int):
    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def draw_meter(reading: int, difficulty: str, rng: random.Random) -> Image.Image:
    W, H = 900, 600
    img = Image.new("RGB", (W, H), (rng.randint(170, 210),) * 3)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([40, 40, W - 40, H - 40], 30, fill=(235, 235, 230), outline=(90, 90, 90), width=6)
    d.text((80, 70), "Single-phase static energy meter", fill=(40, 40, 40), font=font(28))
    d.rectangle([80, 120, 420, 160], fill=(10, 10, 10))                 # serial no. already blacked out
    d.text((440, 125), "S/N", fill=(60, 60, 60), font=font(26))
    # LCD panel
    lcd = (150, 195, 140) if rng.random() < 0.6 else (175, 200, 205)
    d.rectangle([110, 200, W - 110, 400], fill=lcd, outline=(30, 30, 30), width=4)
    digits = f"{reading:06d}"
    big, small = font(110), font(60)
    x0 = 140
    d.text((x0, 230), digits, fill=(20, 25, 20), font=big)
    x1 = d.textbbox((x0, 230), digits, font=big)[2]
    d.ellipse([x1 + 6, 330, x1 + 18, 342], fill=(20, 25, 20))            # decimal point
    d.text((x1 + 24, 282), str(rng.randint(0, 9)), fill=(20, 25, 20), font=small)
    d.text((W - 220, 230), "kWh", fill=(20, 25, 20), font=font(44))
    d.text((130, 360), "1.8.0", fill=(20, 25, 20), font=font(28))
    d.text((90, 430), f"230V  50Hz  10(60)A   imp/kWh 1600", fill=(50, 50, 50), font=font(26))
    d.text((90, 480), f"Tariff T1   {rng.randint(10, 23):02d}:{rng.randint(0, 59):02d}", fill=(50, 50, 50), font=font(26))

    if difficulty in ("medium", "hard"):
        img = img.rotate(rng.uniform(-9, 9), expand=True, fillcolor=(120, 120, 120))
        glare = Image.new("L", img.size, 0)
        gd = ImageDraw.Draw(glare)
        x, y = rng.randint(200, 600), rng.randint(180, 380)
        gd.ellipse([x, y, x + 220, y + 120], fill=110 if difficulty == "medium" else 230)
        img = Image.composite(Image.new("RGB", img.size, (255, 255, 255)), img, glare.filter(ImageFilter.GaussianBlur(40)))
        img = img.filter(ImageFilter.GaussianBlur(1.2 if difficulty == "medium" else 7))
    noise = Image.effect_noise(img.size, 18).convert("RGB")
    img = Image.blend(img, noise, 0.06)
    return img.resize((img.width * 2 // 3, img.height * 2 // 3))


def main() -> None:
    OUT.mkdir(exist_ok=True)
    rng = random.Random(SEED)
    with open(OUT / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "reading_kwh", "difficulty", "kind"])
        for name, reading, difficulty in CASES:
            draw_meter(reading, difficulty, rng).save(OUT / name, optimize=True)
            w.writerow([name, reading, difficulty, "synthetic"])
    print(f"wrote {len(CASES)} images + labels.csv to {OUT}")


if __name__ == "__main__":
    main()
