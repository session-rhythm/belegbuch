"""Generate synthetic receipts for tests and the demo.

Nothing here uses a real person's documents. The slips are drawn from scratch,
the merchants are invented, and every file is named synthetic-*.png so it can
never be mistaken for a real receipt.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _font(size: int):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


@dataclass
class Line:
    label: str
    cents: int
    qty: int = 1


@dataclass
class SyntheticReceipt:
    slug: str
    merchant: str
    city: str
    date: str  # ISO
    lines: list[Line]
    vat_rate: float = 8.1
    payment: str = "card"
    total_override: int | None = None
    notes: list[str] = field(default_factory=list)
    photo_variant: int = 0  # degrees of rotation, so two photos of one slip differ as files

    @property
    def subtotal(self) -> int:
        return sum(l.cents * l.qty for l in self.lines)

    @property
    def vat(self) -> int:
        return int(round(self.subtotal - self.subtotal / (1 + self.vat_rate / 100)))

    @property
    def total(self) -> int:
        return self.total_override if self.total_override is not None else self.subtotal


def _money(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def render(receipt: SyntheticReceipt, path: str) -> str:
    w, h = 520, 340 + 26 * len(receipt.lines)
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    big, body, small = _font(22), _font(17), _font(13)
    y = 22
    d.text((24, y), receipt.merchant, font=big, fill="black"); y += 30
    d.text((24, y), receipt.city, font=small, fill="#333"); y += 22
    d.text((24, y), f"Datum: {receipt.date}", font=small, fill="#333"); y += 26
    d.line((24, y, w - 24, y), fill="#999"); y += 12
    for line in receipt.lines:
        d.text((24, y), line.label[:34], font=body, fill="black")
        d.text((w - 110, y), _money(line.cents * line.qty), font=body, fill="black")
        y += 26
    d.line((24, y, w - 24, y), fill="#999"); y += 10
    d.text((24, y), "Zwischentotal", font=small, fill="#333")
    d.text((w - 110, y), _money(receipt.subtotal), font=small, fill="#333"); y += 22
    d.text((24, y), f"MWST {receipt.vat_rate}% (enthalten)", font=small, fill="#333")
    d.text((w - 110, y), _money(receipt.vat), font=small, fill="#333"); y += 24
    d.text((24, y), "TOTAL CHF", font=big, fill="black")
    d.text((w - 140, y), _money(receipt.total), font=big, fill="black"); y += 34
    d.text((24, y), f"Zahlung: {receipt.payment}", font=small, fill="#333"); y += 18
    for note in receipt.notes:
        d.text((24, y), note, font=small, fill="#555"); y += 16
    d.text((24, h - 22), "SYNTHETIC SAMPLE - NOT A REAL RECEIPT", font=small, fill="#b00")
    if receipt.photo_variant:
        img = img.rotate(receipt.photo_variant, expand=True, fillcolor="white")
    img.save(path)
    return path


CATALOGUE = [
    SyntheticReceipt(
        slug="synthetic-01-metzgerei",
        merchant="Metzgerei Brunner", city="Hochdorf", date="2026-03-14",
        lines=[Line("Wurstplatte 2kg", 6800), Line("Kaseplatte", 4250), Line("Brot", 890)],
    ),
    SyntheticReceipt(
        slug="synthetic-02-getraenke",
        merchant="Getranke Meier", city="Ballwil", date="2026-03-15",
        lines=[Line("Mineralwasser 12x", 1440), Line("Apfelsaft 6x", 1980), Line("Bier 24x", 3600)],
        vat_rate=8.1,
    ),
    SyntheticReceipt(
        slug="synthetic-03-deko",
        merchant="Deko & Fest AG", city="Luzern", date="2026-03-15",
        lines=[Line("Tischdecken", 2400), Line("Servietten", 650), Line("Blumen", 3200)],
    ),
    SyntheticReceipt(
        slug="synthetic-04-plakate",
        merchant="Copyquick Druck", city="Ebikon", date="2026-02-27",
        lines=[Line("Plakate A3 50x", 7500), Line("Flyer 200x", 4800)],
    ),
    SyntheticReceipt(
        slug="synthetic-05-saal",
        merchant="Gemeindesaal Hochdorf", city="Hochdorf", date="2026-03-10",
        lines=[Line("Saalmiete", 25000), Line("Reinigung", 6000)], payment="bank transfer",
    ),
    SyntheticReceipt(
        slug="synthetic-06-musik",
        merchant="Musik Kuhn", city="Sursee", date="2026-03-16",
        lines=[Line("Tonanlage Miete", 18000)], payment="bank transfer",
    ),
    # duplicate of receipt 01, photographed a second time
    SyntheticReceipt(
        slug="synthetic-07-metzgerei-again",
        merchant="Metzgerei Brunner", city="Hochdorf", date="2026-03-14",
        lines=[Line("Wurstplatte 2kg", 6800), Line("Kaseplatte", 4250), Line("Brot", 890)],
        photo_variant=2,
    ),
    # totals do not add up: line items sum to 51.50 but the slip says 71.50
    SyntheticReceipt(
        slug="synthetic-08-baeckerei-bad-total",
        merchant="Backerei Studer", city="Eschenbach", date="2026-03-12",
        lines=[Line("Sandwiches 40x", 4000), Line("Kuchen", 1150)],
        total_override=7150,
    ),
    # dated in the previous year, belongs to the 2025 statement
    SyntheticReceipt(
        slug="synthetic-09-vorjahr",
        merchant="Werbetechnik Sager", city="Rothenburg", date="2025-12-18",
        lines=[Line("Banner 3x", 22500)], payment="bank transfer",
    ),
    SyntheticReceipt(
        slug="synthetic-10-kerzen",
        merchant="Kerzenwerkstatt Lina", city="Sempach", date="2026-03-11",
        lines=[Line("Kerzen 60x", 5400)],
    ),
    SyntheticReceipt(
        slug="synthetic-11-kasse",
        merchant="Kiosk Bahnhof", city="Hochdorf", date="2026-03-15",
        lines=[Line("Wechselgeld Kasse", 10000)], payment="cash",
        notes=["Barbezug fur Kassenwechsel"],
    ),
    SyntheticReceipt(
        slug="synthetic-12-reinigung",
        merchant="Reinigung Huber", city="Emmen", date="2026-03-17",
        lines=[Line("Gebaudereinigung nach Fest", 9000)], payment="bank transfer",
    ),
]


def build_all(out_dir: str) -> list[str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for receipt in CATALOGUE:
        paths.append(render(receipt, os.path.join(out_dir, receipt.slug + ".png")))
    return paths


if __name__ == "__main__":
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "synthetic")
    for p in build_all(here):
        print(p)
