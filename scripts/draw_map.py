"""Draws data/photos/campus_map.png, the map that /about sends.

    uv run --with pillow python scripts/draw_map.py

The layout follows the directory board on campus, so it is a sketch and not to scale. Positions are
pixels on a photo of that board. To move or add something, change the lists below and run this.
"""

from math import atan2, cos, degrees, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "data" / "photos" / "campus_map.png"
LEFT, TOP, RIGHT, BOTTOM = 175, 130, 1105, 1400  # the part of the board to show
ZOOM = 1.5
SMOOTH = 2  # drawn larger, then shrunk, for clean edges
FONTS = ("arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf")

PAPER, ROAD, PATH, WATER = "#f4f1ea", "#ffffff", "#d9d3c7", "#a9d5e8"
INK, EDGE = "#2b2b2b", "#c9c2b4"
SPORTS, HOUSING, YELLOW = "#c98a55", "#b0494a", "#e5bd3f"

PONDS = [
    [(330, 662), (350, 657), (368, 668), (374, 690), (366, 712), (345, 722), (338, 740)]
    + [(352, 765), (390, 790), (430, 815), (450, 835), (446, 856), (425, 850), (400, 828)]
    + [(372, 805), (345, 780), (325, 745), (314, 712), (317, 682)],
    [(418, 722), (445, 724), (460, 742), (456, 765), (452, 780), (480, 784), (500, 769)]
    + [(513, 776), (508, 798), (486, 806), (455, 796), (420, 776), (408, 748)],
]
# Covered walkways, as lines with a width.
PATHS = [
    ([(478, 684), (612, 826), (625, 865)], 17),
    ([(512, 868), (565, 848), (625, 868), (650, 895), (740, 905), (800, 915)], 26),
    ([(625, 865), (640, 768)], 15),
    ([(400, 722), (418, 752), (398, 772), (398, 800), (455, 806), (482, 802), (497, 822)], 13),
    ([(640, 1014), (672, 1014)], 18),
    ([(782, 925), (784, 1235)], 14),
    ([(804, 925), (782, 1090), (818, 1248)], 14),
    ([(765, 1038), (800, 1038)], 18),
]
ROADS = [
    ([(195, 1077), (845, 1271)], 16),  # Upper Changi Road East
    ([(664, 258), (720, 348), (780, 415), (880, 485), (985, 562), (1085, 640)], 34),
    ([(1045, 450), (1000, 565), (975, 640), (942, 745), (950, 890), (954, 1070), (934, 1222)], 33),
    ([(668, 304), (398, 472), (310, 526), (268, 580), (222, 688), (216, 720), (232, 748)], 8),
    ([(232, 748), (388, 874), (436, 897), (530, 990), (640, 1046), (657, 1040), (646, 922)], 8),
    ([(398, 472), (442, 548), (500, 588), (633, 706), (640, 752)], 8),
    ([(500, 588), (462, 630), (376, 684)], 8),
    ([(633, 706), (690, 642), (795, 636), (832, 585), (880, 512)], 8),
    ([(716, 642), (708, 672), (690, 694)], 7),
    ([(832, 585), (905, 625), (912, 650), (882, 708), (858, 716), (836, 700), (834, 680)], 8),
    ([(834, 680), (876, 612)], 8),
    ([(436, 897), (512, 868)], 8),
    ([(530, 990), (586, 868)], 8),
    ([(413, 1135), (420, 1114), (440, 1108), (476, 1119)], 8),
]
LOOP = (836, 874, 920, 918)  # the roundabout by the library

# name, text size, middle of the text, colour, outline
SHAPES = [
    ("Stadium", 17, (697, 487), SPORTS)
    + ([(648, 328), (850, 520), (846, 548), (762, 636), (736, 634), (546, 446), (548, 420)],),
    ("", 0, None, SPORTS, [(514, 416), (534, 438), (506, 470), (484, 450)]),
    ("Courts", 12, (470, 486), SPORTS, [(480, 453), (502, 474), (461, 519), (436, 494)]),
    ("Pool", 15, (521, 507), SPORTS, [(541, 447), (576, 484), (502, 567), (467, 528)]),
    ("Block 61\nSports and\nRecreation\nCentre", 13, (600, 588), SPORTS)
    + ([(584, 494), (686, 594), (686, 618), (620, 685), (572, 634), (510, 580)],),
    ("Design AI\nFab Lab", 12, (916, 584), "#d8709f")
    + ([(893, 537), (967, 592), (940, 631), (865, 573)],),
    ("", 0, None, HOUSING, [(516, 618), (568, 668), (508, 716), (468, 672)]),
    (
        "",
        0,
        None,
        HOUSING,
        [(545, 690), (560, 668), (604, 704), (556, 756), (538, 742), (578, 706)],
    ),
    ("Block 55", 13, (438, 688), HOUSING, [(470, 668), (484, 684), (418, 727), (404, 706)]),
    ("Block 53", 13, (366, 738), HOUSING)
    + ([(340, 722), (380, 702), (408, 718), (404, 742), (378, 752), (366, 768), (352, 752)],),
    ("Block 57", 13, (487, 736), HOUSING, [(502, 704), (516, 720), (468, 777), (452, 760)]),
    ("Block 59", 13, (540, 787), HOUSING)
    + ([(545, 750), (562, 756), (544, 800), (532, 838), (514, 832), (522, 792)],),
    ("Block 51", 13, (482, 845), HOUSING)
    + ([(454, 830), (482, 816), (520, 836), (516, 856), (478, 874), (462, 858)],),
    ("Building 3", 15, (686, 823), "#4d7fc4")
    + (
        [(648, 778), (738, 834), (739, 776), (752, 770), (767, 782), (764, 872), (744, 884)]
        + [(720, 866), (633, 822)],
    ),
    ("Building 5", 17, (597, 966), "#e8703f")
    + ([(596, 868), (630, 886), (650, 1022), (640, 1034), (552, 1000), (545, 984)],),
    ("Building 2", 17, (716, 1034), "#6f52a0")
    + ([(660, 906), (767, 930), (764, 1152), (682, 1130)],),
    ("Building 1", 17, (847, 1038), "#4fa45f")
    + ([(818, 926), (906, 938), (886, 1130), (818, 1154), (792, 1040)],),
    ("Parcel D", 13, (507, 1046), YELLOW)
    + (
        [(480, 1013), (544, 1036), (546, 1064), (516, 1112), (468, 1106), (502, 1088)]
        + [(508, 1060), (472, 1046)],
    ),
]
COURTYARDS = [
    [(690, 940), (738, 950), (734, 1016), (698, 1012)],
    [(705, 1061), (741, 1063), (738, 1112), (709, 1106)],
    [(836, 959), (874, 962), (870, 1017), (831, 1014)],
    [(824, 1056), (861, 1060), (856, 1112), (836, 1117)],
]
PITCH = [(679, 378), (797, 504), (712, 590), (594, 465)]

# What each round marker means, and where they go.
MARKERS = {
    "P": ("Car park", "#2f5fa8"),
    "D": ("Drop-off point", "#1f7a72"),
    "B": ("Bus stop", "#3d3d3d"),
    "M": ("Upper Changi MRT", "#1d5fbf"),
    "K": ("Playground", "#d9822b"),
}
SPOTS = [
    *(("P", x, y) for x, y in ((458, 612), (673, 712), (872, 662), (842, 858))),
    *(("D", x, y) for x, y in ((378, 684), (611, 688), (556, 636), (878, 896))),
    *(("B", x, y) for x, y in ((904, 832), (984, 920), (750, 1222), (590, 1214))),
    ("M", 744, 1132),
    ("K", 392, 632),
]
NOTES = [
    ("Bus 20", (897, 808)),
    ("Bus 20", (1018, 896)),
    ("Bus 2, 5, 24", (690, 1202)),
    ("Bus 2, 5, 24", (590, 1240)),
    ("Antique\nhouses", (428, 787)),
]
ROAD_NAMES = [
    ("Changi South Ave 1", (850, 463), (880, 485)),
    ("Somapah Road", (952, 980), (954, 1040)),
    ("Upper Changi Road East", (400, 1138), (500, 1168)),
]


def font(size: float) -> ImageFont.FreeTypeFont:
    pixels = round(size * ZOOM * SMOOTH)
    for name in FONTS:
        try:
            return ImageFont.truetype(name, pixels)
        except OSError:
            continue
    return ImageFont.load_default(pixels)


def at(x: float, y: float) -> tuple[float, float]:
    return (x - LEFT) * ZOOM * SMOOTH, (y - TOP) * ZOOM * SMOOTH


class Map:
    def __init__(self):
        self.image = Image.new("RGB", tuple(map(round, at(RIGHT, BOTTOM))), PAPER)
        self.draw = ImageDraw.Draw(self.image)

    def line(self, points: list, width: float, colour: str) -> None:
        pixels, thick = [at(*p) for p in points], width * ZOOM * SMOOTH
        self.draw.line(pixels, colour, round(thick), joint="curve")
        for x, y in pixels:  # round ends
            r = thick / 2
            self.draw.ellipse((x - r, y - r, x + r, y + r), colour)

    def shape(self, points: list, colour: str) -> None:
        self.draw.polygon([at(*p) for p in points], colour)
        self.line([*points, points[0]], 5, colour)  # softens the corners

    def words(self, text: str, size: float, where: tuple, colour: str, halo: str = "") -> None:
        self.draw.multiline_text(
            at(*where),
            text,
            colour,
            font(size),
            anchor="mm",
            align="center",
            stroke_width=round(2 * ZOOM * SMOOTH) if halo else 0,
            stroke_fill=halo or None,
        )

    def words_along(self, text: str, start: tuple, end: tuple) -> None:
        letters = font(12)
        box = letters.getbbox(text)
        tile = Image.new("L", (box[2] + 8, box[3] + 8))
        ImageDraw.Draw(tile).text((4, 4), text, 255, letters)
        angle = -degrees(atan2(end[1] - start[1], end[0] - start[0]))
        tile = tile.rotate(angle, expand=True, resample=Image.BICUBIC)
        x, y = at(*start)
        self.image.paste(INK, (round(x - tile.width / 2), round(y - tile.height / 2)), tile)

    def marker(self, kind: str, x: float, y: float) -> None:
        (left, top), (right, bottom) = at(x - 12, y - 12), at(x + 12, y + 12)
        ring = 2 * ZOOM * SMOOTH
        self.draw.ellipse((left - ring, top - ring, right + ring, bottom + ring), "white")
        self.draw.ellipse((left, top, right, bottom), MARKERS[kind][1])
        self.words(kind, 14, (x, y), "white")

    def north(self, x: float, y: float) -> None:
        turn = pi - 0.17  # on this board, north is to the left and slightly down
        tip = (x + 46 * cos(turn), y + 46 * sin(turn))
        self.line([(x, y), tip], 4, INK)
        for side in (0.6, -0.6):
            barb = (tip[0] - 14 * cos(turn + side), tip[1] - 14 * sin(turn + side))
            self.line([tip, barb], 4, INK)
        self.words("N", 16, (tip[0] - 15, tip[1] + 2), INK)


def draw() -> Image.Image:
    board = Map()
    board.words("SUTD campus map", 30, (330, 168), INK)
    board.words("A sketch, not to scale", 15, (271, 200), "#6b665c")
    for pond in PONDS:
        board.shape(pond, WATER)
    for points, width in PATHS:
        board.line(points, width, PATH)
    for extra, colour in ((3, EDGE), (0, ROAD)):  # edges first, so that junctions stay open
        for points, width in ROADS:
            board.line(points, width + extra, colour)
        board.draw.rounded_rectangle(
            (
                *at(LOOP[0] - extra / 2, LOOP[1] - extra / 2),
                *at(LOOP[2] + extra / 2, LOOP[3] + extra / 2),
            ),
            40,
            outline=colour,
            width=round((8 + extra) * ZOOM * SMOOTH),
        )
        board.line([(916, 896), (940, 896)], 8 + extra, colour)
    for *_, colour, points in SHAPES:
        board.shape(points, colour)
    for points in COURTYARDS:
        board.shape(points, PAPER)
    board.draw.polygon([at(*p) for p in PITCH], outline="#8f5c31", width=3)
    for name, size, middle, colour, _ in SHAPES:
        if name:
            ink = INK if colour == YELLOW else "white"
            board.words(name, size, middle, ink, "" if size > 13 else colour)
    for name, start, end in ROAD_NAMES:
        board.words_along(name, start, end)
    for text, where in NOTES:
        board.words(text, 12, where, INK, PAPER if "Bus" in text else WATER)
    for spot in SPOTS:
        board.marker(*spot)
    board.north(1060, 168)
    for number, (kind, (meaning, _)) in enumerate(MARKERS.items()):
        x, y = 200 + 300 * (number % 3), 1325 + 40 * (number // 3)
        board.marker(kind, x, y)
        board.draw.text(at(x + 20, y), meaning, INK, font(15), anchor="lm")
    size = board.image.width // SMOOTH, board.image.height // SMOOTH
    return board.image.resize(size, Image.LANCZOS)


if __name__ == "__main__":
    draw().quantize(128).save(OUT, optimize=True)
    print(f"Wrote {OUT} ({OUT.stat().st_size // 1000} KB)")
