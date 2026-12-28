"""Map-Scripts (maps/<map>.script) reparieren, an denen das Spiel beim Laden abbricht.

Manche ältere Maps haben eine geschweifte Klammer zu viel: Ein Block endet zu früh, und seine letzten Ereignisse stehen
allein da ("G_Script_ScriptParse(), Error: '{' expected"). Das Spiel lädt die Map dann gar nicht (z. B. alcazaba_assault).
Repariert wird nur genau das; ein Script ohne diesen Fehler bleibt unangetastet. Die pk3 selbst wird nie geändert.
"""
from __future__ import annotations

import re

_TOKEN = re.compile(r'//[^\n]*|/\*.*?\*/|"[^"\n]*"?|[{}]|[^\s{}"]+', re.S)


def _tokens(text: str, pos: int = 0):
    for m in _TOKEN.finditer(text, pos):
        if not m.group().startswith(("//", "/*")):
            yield m


def _blocks(text: str) -> tuple[dict[str, int], int | None]:
    """Oberste Ebene lesen: Name → Stelle hinter seiner "{"; dazu die Stelle des ersten Worts ohne Block (oder None)."""
    blocks, depth, name = {}, 0, None
    for m in _tokens(text):
        t = m.group()
        if depth == 0:
            if t == "{" and name:
                blocks.setdefault(name[0].strip('"').lower(), m.end())
                depth, name = 1, None
            elif t in "{}" or name:
                return blocks, name[1] if name else m.start()
            else:
                name = (t, m.start())
        else:
            depth += (t == "{") - (t == "}")
    return blocks, None


def repair(text: str) -> str | None:
    """Das reparierte Script, oder None, wenn nichts zu tun ist oder der Fehler ein anderer ist."""
    changed = False
    for _ in range(20):
        blocks, start = _blocks(text)
        if start is None:
            return text if changed else None
        # Das herrenlose Stück geht bis zu der "}", die keine offene "{" mehr hat.
        depth, end, after = 0, len(text), len(text)
        for m in _tokens(text, start):
            depth += (m.group() == "{") - (m.group() == "}")
            if depth < 0:
                end, after = m.start(), m.end()
                break
        piece = text[start:end]
        events = re.findall(r"^\s*trigger\s+(\S+)\s*(?=\{|$)", piece, re.M)
        # Wem gehört es? Wer solche Ereignisse auslöst, nennt den Besitzer: "trigger <Besitzer> <Ereignis>"
        owner = None
        rest = text[:start] + text[after:]
        for ev in events:
            m = re.search(rf"^\s*trigger\s+(\S+)\s+{re.escape(ev)}\s*$", rest, re.M | re.I)
            if m and m.group(1).lower() in blocks:
                owner = m.group(1).lower()
                break
        if not piece.strip():
            text = rest                                 # nur eine Klammer zu viel
        elif owner:
            text = rest
            at = _blocks(text)[0].get(owner)
            if at is None:
                return None
            text = text[:at] + "\n" + piece + "\n" + text[at:]
        else:
            # Besitzer unbekannt: unter einem Namen ablegen, den es in der Map nicht gibt – dann lädt sie wenigstens
            text = text[:start] + "mapvideo_ohne_block\n{\n" + piece + "}\n" + text[after:]
        changed = True
    return None
