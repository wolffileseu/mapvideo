"""Vorschaubild aus der Photoshop-Vorlage (PSD): Bild-Ebene austauschen, Titel/Untertitel neu setzen.

Erwartete Ebenen (Namen wie in der Wolffiles-Vorlage, Groß/klein egal):
  Smartobjekt/Bild mit „BILD“ oder „IMAGE“ im Namen      → wird durch das Bild aus der Map ersetzt
  Gruppe „BILD“ (Anpassungen + Verlauf)                     → Farbe/Helligkeit/Kontrast nachgebildet, Verlauf übernommen
  Text „… weiss/white“, „… rot/red“, „… unter/sub…“         → Titel weiß, Titel rot, Untertitel
  Text „Text Banner“                                         → Spiel („ENEMY TERRITORY MAP“)
Alle anderen Ebenen (Banner, Logo …) bleiben wie in der PSD. Schatten/Schein der Texte werden nachgebaut,
weil Photoshop-Effekte nicht außerhalb von Photoshop berechnet werden können.
"""
from __future__ import annotations

import logging
import os

logging.getLogger("psd_tools").setLevel(logging.ERROR)   # „Unknown key: TlpD“ nicht anzeigen
import platform
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ASSETS = Path(__file__).parent / "assets"
ADJUSTMENTS = {"brightnesscontrast", "levels", "curves", "exposure", "vibrance", "huesaturation", "colorbalance",
               "blackandwhite", "photofilter", "channelmixer", "colorlookup", "invert", "posterize", "threshold",
               "selectivecolor", "gradientmap"}
VERSION_WORD = re.compile(r"^(b|beta|v|rc|a|alpha|te|r)?\d+[a-z]?$|^(final|fix|fixed)$", re.I)


@dataclass
class TextSpec:
    x: float
    baseline: float
    size: float
    color: tuple
    tracking: float          # in 1/1000 em
    font: str
    effects: list
    right: float             # rechter Rand in der Vorlage


def split_title(title: str) -> tuple[str, str]:
    """„Supply Depot“ → („SUPPLY“, „DEPOT“); Versionsangaben bleiben beim roten Teil („GRASS B2“)."""
    words = title.upper().split()
    if len(words) < 2:
        return "", " ".join(words)
    n = 2 if VERSION_WORD.match(words[-1]) and len(words) >= 3 else 1
    return " ".join(words[:-n]), " ".join(words[-n:])


def _font(name: str, size: float, base: Path | None) -> ImageFont.FreeTypeFont:
    size = max(8, int(round(size)))
    cands: list[tuple[Path, str | None]] = []
    if base:
        cands += [(p, None) for p in sorted((base / "vorlage").glob("*.[ot]tf"))]
    if "bahnschrift" in name.lower():
        win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "bahnschrift.ttf"
        cands.append((win, "Condensed" if "condensed" in name.lower() else None))
    cands.append((ASSETS / "BarlowCondensed-Medium.ttf", None))
    for path, var in cands:
        if path.exists():
            f = ImageFont.truetype(str(path), size)
            if var:
                try:
                    f.set_variation_by_name(var)
                except Exception:  # noqa: BLE001
                    pass
            return f
    return ImageFont.truetype(str(ASSETS / "DejaVuSans-Bold.ttf"), size)


def _width(text: str, font, tracking: float) -> float:
    if not text:
        return 0.0
    extra = tracking / 1000 * font.size
    return sum(font.getlength(c) for c in text) + extra * (len(text) - 1)


def _mask(size, text, font, x, baseline, tracking) -> Image.Image:
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    extra = tracking / 1000 * font.size
    for c in text:
        d.text((x, baseline), c, font=font, fill=255, anchor="ls")
        x += font.getlength(c) + extra
    return m


def _color(c) -> tuple:
    return tuple(int(round(v)) for v in c)


def _draw_text(canvas: Image.Image, spec: TextSpec, text: str, size: float, x: float, base: Path | None) -> None:
    if not text:
        return
    font = _font(spec.font, size, base)
    mask = _mask(canvas.size, text, font, x, spec.baseline, spec.tracking)
    scale = size / spec.size
    for kind, e in spec.effects:
        if kind == "DropShadow":
            import math
            d = (e.get("distance") or 0) * scale
            a = math.radians(e.get("angle") or 90)
            sh = ImageChops.offset(mask, int(round(-math.cos(a) * d)), int(round(math.sin(a) * d)))
            blur = max(1.0, (e.get("size") or 10) * scale / 2.2)
            sh = sh.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * (e.get("opacity") or 75) / 100))
            canvas.paste(Image.new("RGB", canvas.size, _color(e["color"])), (0, 0), sh)
        elif kind == "OuterGlow":
            size_px = (e.get("size") or 20) * scale
            spread = (e.get("spread") or 0) / 100
            g = mask
            if spread:
                k = max(3, int(size_px * spread) | 1)
                g = g.filter(ImageFilter.MaxFilter(k))
            g = g.filter(ImageFilter.GaussianBlur(max(1.0, size_px / 2.0)))
            g = g.point(lambda v: min(255, int(v * 2.6 * (e.get("opacity") or 75) / 100)))
            canvas.paste(Image.new("RGB", canvas.size, _color(e["color"])), (0, 0), g)
    canvas.paste(Image.new("RGB", canvas.size, spec.color), (0, 0), mask)


class PsdTemplate:
    def __init__(self, path: Path, base: Path | None = None):
        from psd_tools import PSDImage
        self.base = base
        self.psd = PSDImage.open(path)
        self.size = self.psd.size
        self.texts: dict[str, TextSpec] = {}
        self.text_layers = set()
        self.roles: dict[int, str] = {}
        self.image_layer = None
        self.adjust = {"vibrance": 0, "saturation": 0, "brightness": 0, "contrast": 0}
        self.overlays: list = []        # (layer, ist_titelgruppe)
        for layer in self.psd.descendants():
            name = layer.name.lower()
            if layer.kind == "type":
                role = ("red" if re.search(r"\brot\b|\bred\b", name) else
                        "white" if re.search(r"weiss|weiß|white", name) else
                        "sub" if re.search(r"unter|sub", name) else
                        "banner" if "banner" in name else None)
                if role:
                    self.texts[role] = self._spec(layer)
                    self.text_layers.add(id(layer))
                    self.roles[id(layer)] = role
            elif layer.kind in ("smartobject", "pixel") and re.search(r"bild|image|screenshot", name) and not self.image_layer:
                self.image_layer = layer
            elif layer.kind == "vibrance":
                self.adjust["vibrance"] = layer.vibrance or 0
                self.adjust["saturation"] = layer.saturation or 0
            elif layer.kind == "brightnesscontrast":
                self.adjust["brightness"] = layer.brightness or 0
                self.adjust["contrast"] = layer.contrast or 0

    @staticmethod
    def _spec(layer) -> TextSpec:
        style = layer.engine_dict["StyleRun"]["RunArray"][0]["StyleSheet"]["StyleSheetData"]
        fonts = [str(getattr(f["Name"], "value", f["Name"])).strip("\x00") for f in layer.resource_dict["FontSet"]]
        fill = style.get("FillColor", {}).get("Values", [1, 1, 1, 1])
        sx = layer.transform[0] if layer.transform else 1.0
        effects = []
        for e in layer.effects:
            if getattr(e, "enabled", True):
                c = getattr(e, "color", None) or {}
                vals = list(c.values()) if isinstance(c, dict) else [0, 0, 0]
                effects.append((e.__class__.__name__, {
                    "color": vals[:3] if len(vals) >= 3 else [0, 0, 0],
                    "opacity": getattr(e, "opacity", 75), "angle": getattr(e, "angle", 90),
                    "distance": getattr(e, "distance", 0), "size": getattr(e, "size", 10),
                    "spread": getattr(e, "spread", 0)}))
        return TextSpec(x=layer.transform[4], baseline=layer.transform[5], size=float(style.get("FontSize", 100)) * sx,
                        color=tuple(int(v * 255) for v in fill[1:4]), tracking=float(style.get("Tracking", 0)),
                        font=fonts[int(style.get("Font", 0))] if fonts else "", effects=effects, right=layer.bbox[2])

    # ------------------------------------------------------------------ Bild
    def _background(self, shot: Image.Image) -> Image.Image:
        W, H = self.size
        s = max(W / shot.width, H / shot.height)
        img = shot.convert("RGB").resize((int(shot.width * s + 0.5), int(shot.height * s + 0.5)), Image.LANCZOS)
        l, t = (img.width - W) // 2, (img.height - H) // 2
        img = img.crop((l, t, l + W, t + H))
        a = self.adjust
        img = ImageEnhance.Color(img).enhance(1 + (a["vibrance"] * 0.6 + a["saturation"]) / 100)
        img = ImageEnhance.Brightness(img).enhance(1 + a["brightness"] / 250)
        img = ImageEnhance.Contrast(img).enhance(1 + a["contrast"] / 150)
        return img

    def render(self, shot: Image.Image, white: str, red: str, sub: str, banner: str | None, out: Path,
               out_size: tuple[int, int] = (1280, 720)) -> Path:
        canvas = self._background(shot)
        title_done = False
        for layer in self.psd:                       # oberste Ebene, von unten nach oben
            if not layer.visible or layer is self.image_layer or layer.name.lower() == "background":
                continue
            has_text = any(id(l) in self.text_layers for l in (layer.descendants() if layer.is_group() else [layer]))
            is_title = any(self.roles.get(id(l)) in ("white", "red", "sub")
                           for l in (layer.descendants() if layer.is_group() else [layer]))
            if is_title and not title_done:
                self._titles(canvas, white, red, sub)
                title_done = True
                rest = [l for l in layer.descendants() if id(l) not in self.text_layers and l.kind != "group"] if layer.is_group() else []
                if not rest:
                    continue
            if layer.kind in ADJUSTMENTS:
                continue
            im = layer.composite(layer_filter=lambda l: l.visible and id(l) not in self.text_layers
                                 and l.kind not in ADJUSTMENTS)
            if im is None:
                continue
            canvas.paste(im.convert("RGB"), layer.bbox[:2], im.convert("RGBA").split()[-1])
            if has_text and not is_title and "banner" in self.texts and banner:
                spec = self.texts["banner"]
                _draw_text(canvas, spec, banner.upper(), spec.size, spec.x, self.base)
        if not title_done:
            self._titles(canvas, white, red, sub)
        canvas.resize(out_size, Image.LANCZOS).save(out, quality=92)
        return out

    def _titles(self, canvas, white: str, red: str, sub: str) -> None:
        T = self.texts
        ref = T.get("white") or T.get("red")
        if not ref:
            return
        size = ref.size
        gap_em = 0.3
        if "white" in T and "red" in T:
            wf = _font(T["white"].font, 100, self.base)
            gap_em = max(0.1, (T["red"].x - T["white"].right) / T["white"].size)
        max_w = self.size[0] - 2 * ref.x
        for _ in range(40):                          # zu lang → kleiner
            fw = _font(ref.font, size, self.base)
            total = _width(white, fw, ref.tracking) + (_width(" ", fw, 0) * 0 + gap_em * size if white and red else 0) \
                + _width(red, _font((T.get("red") or ref).font, size, self.base), (T.get("red") or ref).tracking)
            if total <= max_w or size < ref.size * 0.4:
                break
            size *= 0.94
        x = ref.x
        if white and "white" in T:
            _draw_text(canvas, T["white"], white, size, x, self.base)
            x += _width(white, _font(T["white"].font, size, self.base), T["white"].tracking) + gap_em * size
        if red and "red" in T:
            _draw_text(canvas, T["red"], red, size, x, self.base)
        if sub and "sub" in T:
            s = T["sub"]
            ssize = s.size
            while _width(sub, _font(s.font, ssize, self.base), s.tracking) > max_w and ssize > s.size * 0.4:
                ssize *= 0.94
            _draw_text(canvas, s, sub.upper(), ssize, s.x, self.base)


def find_template(base: Path) -> Path | None:
    own = sorted((base / "vorlage").glob("*.psd")) if (base / "vorlage").exists() else []
    if own:
        return own[0]
    bundled = ASSETS / "thumbnail_vorlage.psd"
    return bundled if bundled.exists() else None
