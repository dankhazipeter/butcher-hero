#!/usr/bin/env python3
"""Butcher Hero mentésszerkesztő — Crystal Jar számláló és példányszám (364–366).

A 362-ben visszafejtett hash-receptre épül:
    hash = BitConverter.ToString(MD5(data + msgpack_str(SECRET)
                                     + optimális_int_kódolás(salt)))
A receptet és a SECRET kulcsot a scripts/butcher-save-hash.py modulból
használja. A 363 szerint a PlayerPrefs cloud_save_local_hash /
cloud_save_local_untrusted kulcsokat is összehangolja, hogy a módosított
mentést a trust-réteg elfogadja és a felhői szinkron vigye.

Módok (csak olvasás, ha nincs mód megadva; írás csak a felsorolt módokkal):
    butcher-save-edit.py --check             # állapot: hash, a --item tárgy adatai, plist
    butcher-save-edit.py --items             # a mentés összes tárgya (key, level, copies)
    butcher-save-edit.py --sections          # a mentés 32 adatszekciója
    butcher-save-edit.py --section vip       # egy szekció kibontása (--depth N|all, alap 2)
    butcher-save-edit.py --section player.items        # mélyebb útvonal is
    butcher-save-edit.py --tree player.items.crystal_jar  # teljes mélység, színezve
    butcher-save-edit.py --tree              # a teljes mentés minden mélységben
                                             # (--color/--no-color; alap: terminálban szín)
    butcher-save-edit.py --jar N             # Jar-számláló N-re ('+N'/'-N' relatív)
    butcher-save-edit.py --copies N          # a --item tárgy példányszáma N-re
    butcher-save-edit.py --item gem_ring --copies +1   # pl. gem_ring +1 példány
    butcher-save-edit.py --set-field crystals.geodes_opened_count +1   # tetszőleges szám-mező
    butcher-save-edit.py --set-field player.items.gem_ring.copies +1  # tárgy mezője kulcs szerint
    butcher-save-edit.py --batch save-batches/napi-procok.txt [--dry-run]  # több mező, egy írás
    butcher-save-edit.py --set-field user.in_apps_bought_value_in_rewarded +100  # tört mező is
    butcher-save-edit.py --revert            # utolsó biztonsági mentés vissza
    butcher-save-edit.py --revert 20261121-074105-save-edit   # adott mentésből
    butcher-save-edit.py --diff              # mostani vs. legutóbbi mentés diff
    butcher-save-edit.py --diff 20261121-074105-save-edit     # adott mentéshez
    butcher-save-edit.py … --secret KULCS    # más hash-kulccsal (új verzió)

Az alapértelmezett tárgy a crystal_jar; a --item bármelyik tárgykulcsra
átvált (a kulcsok listája: --items). A --set-field a fa-nézet útvonalán
(szekció.mező[.almező…], tömbindex .3 vagy [3], tárgykulcs pl.
player.items.gem_ring.copies, pontot tartalmazó kulcs is) állít bármely int- vagy
tört- (float32/64) mezőt; az útvonalat a Butcher Hero Autoplayer app „Mentés”
nézete is megmutatja, kész paranccsal —
tört mezőnél az eredeti kódolást megtartja, tört érték int mezőn hibát ad;
időbélyeg- és verziószerű neveknél figyelmeztet.

A --jar/--copies minden MessagePack-kódolási átmenetet kezel (fixnum, uint8,
uint16, uint32, int8/16/32): azonos hossz esetén helyben cserél, változó
hossznál újraépíti a fájlt. Minden írás előtt ellenőrzi, hogy a játék nem fut
és a jelenlegi mentés hash-e érvényes, majd SHA-256 manifestes biztonsági
mentést készít. A konténer eléréséhez Teljes lemezhozzáférés kell.
"""
import datetime
import hashlib
import importlib.util
import json
import os
import plistlib
import shutil
import struct
import subprocess
import sys

# A hash-recept (SECRET-tel együtt) a testvér-modulból:
_HERE = os.path.dirname(os.path.abspath(__file__))


def _load_recipe_module():
    path = os.path.join(_HERE, "butcher-save-hash.py")
    spec = importlib.util.spec_from_file_location("butcher_save_hash", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_bsh = _load_recipe_module()
compute_hash = _bsh.compute_hash
msgpack_write_int = _bsh.msgpack_write_int

CONTAINER = os.path.expanduser(
    "~/Library/Containers/com.multicastgames.butcher/Data")
DOCS = os.path.join(CONTAINER, "Documents")
PLIST = os.path.join(CONTAINER, "Library/Preferences/com.multicastgames.butcher.plist")
BACKUP_ROOT = os.path.expanduser(
    "~/Library/Application Support/Butcher Hero/save-backups")
HASH_KEY = "cloud_save_local_hash"
UNTRUSTED_KEY = "cloud_save_local_untrusted"
GAME_PROCESS = "ButcherherohooknchewRPG"
JAR_ITEM = "crystal_jar"
JAR_COUNTER = "accessory_crystal_jar_ability_1"

# Ismert, játéklogikát vezető mezők: szerkesztésük a játék reakciójától függ.
# (2026-11-21, 371-es javítás: a 370-es "funkciótörés" diagnózis TÉVES volt —
#  a valós hiba a 369-es resolve_value int→float regresszió volt. A mező
#  szerkesztése 3950-ig bizonyítottan rendben; a következő VIP-ugrás a
#  játékban 5000-nél van.)
RISKY_FIELDS = {
    "user.in_apps_bought_value_in_rewarded":
        "VIP-szintet vezető mező (a játék 5000-nél jelzi a következő ugrást); "
        "nagy ugrásnál a játék reakciója ismeretlen — kis lépések, mentés "
        "előtti backup, utána save-diff (371)",
}


def risky_note(path):
    """Figyelmeztetés kockázatos mezőútvonalhoz (None, ha nincs kockázat)."""
    for prefix, note in RISKY_FIELDS.items():
        if path == prefix or path.startswith(prefix + "."):
            return note
    if any(token in path.lower() for token in ("_ts", "timestamp", "time", "version")):
        return "időbélyeg-/verziószerű mező — a 366-os irányelv szerint kockázatos"
    return None


# ------------------------- MessagePack (pozíciókövető) -------------------------

class MP:
    """Minimális MessagePack olvasó: (érték, kezdőpozíció, végpozíció)."""

    def __init__(self, buf):
        self.buf = buf

    def read(self, pos):
        buf = self.buf
        start = pos
        code = buf[pos]
        if code <= 0x7F:
            return code, start, pos + 1
        if code >= 0xE0:
            return code - 0x100, start, pos + 1
        if 0xA0 <= code <= 0xBF:
            n = code & 0x1F
            return buf[pos + 1:pos + 1 + n].decode("utf-8", "replace"), start, pos + 1 + n
        if 0x80 <= code <= 0x8F:
            return self.map(pos, code & 0x0F)
        if 0x90 <= code <= 0x9F:
            return self.array(pos, code & 0x0F)
        if code == 0xC0:
            return None, start, pos + 1
        if code == 0xC2:
            return False, start, pos + 1
        if code == 0xC3:
            return True, start, pos + 1
        fmt = {0xC4: (1, "bin"), 0xC5: (2, "bin"), 0xC6: (4, "bin"),
               0xC7: (1, "ext"), 0xC8: (2, "ext"), 0xC9: (4, "ext"),
               0xD9: (1, "str"), 0xDA: (2, "str"), 0xDB: (4, "str")}
        if code in fmt:
            width, kind = fmt[code]
            n = int.from_bytes(buf[pos + 1:pos + 1 + width], "big")
            head = 1 + width + (1 if kind == "ext" else 0)
            raw = buf[pos + head:pos + head + n]
            if kind == "bin":
                return bytes(raw), start, pos + head + n
            if kind == "ext":
                return ("ext", buf[pos + 1 + width], bytes(raw)), start, pos + head + n
            return raw.decode("utf-8", "replace"), start, pos + head + n
        ints = {0xCC: (1, False), 0xCD: (2, False), 0xCE: (4, False), 0xCF: (8, False),
                0xD0: (1, True), 0xD1: (2, True), 0xD2: (4, True), 0xD3: (8, True)}
        if code in ints:
            n, signed = ints[code]
            v = int.from_bytes(buf[pos + 1:pos + 1 + n], "big", signed=signed)
            return v, start, pos + 1 + n
        if code in (0xCA, 0xCB):
            n = 4 if code == 0xCA else 8
            v = struct.unpack_from(">f" if n == 4 else ">d", buf, pos + 1)[0]
            return v, start, pos + 1 + n
        if code == 0xDC:
            return self.array(pos, struct.unpack_from(">H", buf, pos + 1)[0], 3)
        if code == 0xDD:
            return self.array(pos, struct.unpack_from(">I", buf, pos + 1)[0], 5)
        if code == 0xDE:
            return self.map(pos, struct.unpack_from(">H", buf, pos + 1)[0], 3)
        if code == 0xDF:
            return self.map(pos, struct.unpack_from(">I", buf, pos + 1)[0], 5)
        if 0xD4 <= code <= 0xD8:
            n = {0xD4: 1, 0xD5: 2, 0xD6: 4, 0xD7: 8, 0xD8: 16}[code]
            return ("ext", buf[pos + 1], bytes(buf[pos + 2:pos + 2 + n])), start, pos + 2 + n
        raise ValueError(f"ismeretlen msgpack kód 0x{code:02X} @0x{pos:X}")

    def array(self, pos, n, head=None):
        start = pos
        if head is None:
            b = self.buf[pos]
            head = 1 if (b <= 0x9F or b in (0xDC, 0xDD)) else 0
        p = pos + head
        items = []
        for _ in range(n):
            v, s, e = self.read(p)
            items.append((v, s, e))
            p = e
        return items, start, p

    def map(self, pos, n, head=None):
        start = pos
        if head is None:
            b = self.buf[pos]
            head = 1 if (b <= 0x8F or b in (0xDE, 0xDF)) else 0
        p = pos + head
        fields = []
        for _ in range(n):
            k, ks, ke = self.read(p)
            p = ke
            v, vs, ve = self.read(p)
            p = ve
            fields.append((k, v, ks, ke, vs, ve))
        return fields, start, p


_COLORS = {"key": "1;36", "label": "1;35", "str": "32", "num": "33",
           "bool": "35", "none": "2", "meta": "2"}


def _painter(enabled):
    """ANSI-színező: (fajta, szöveg) → szöveg; kikapcsolva változatlan."""
    if not enabled:
        return lambda kind, text: text
    return lambda kind, text: f"\033[{_COLORS[kind]}m{text}\033[0m"


def want_color(flag):
    """--color / --no-color, különben: terminál és nincs NO_COLOR."""
    if flag is not None:
        return flag
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def str_content_offset(buf, value_start):
    """Egy msgpack sztring tartalmának kezdőpozíciója (fejléc átugrása)."""
    code = buf[value_start]
    if 0xA0 <= code <= 0xBF:
        return value_start + 1
    if code == 0xD9:
        return value_start + 2
    if code == 0xDA:
        return value_start + 3
    if code == 0xDB:
        return value_start + 5
    raise ValueError(f"nem sztring mező (0x{code:02X})")


# ------------------------------ Mentés-elemzés ------------------------------


class MissingPath(ValueError):
    """Az útvonal (vagy egy szülője) nem létezik a mentésben — pl. egy napi számláló,
    amit a játék még nem hozott létre. A csomag (save-batch) ezt átugorja (378)."""

class Save:
    def __init__(self, buf):
        self.buf = buf
        root, _, _ = MP(buf).read(0)
        if not isinstance(root, list):
            raise ValueError("A gyökér nem map — nem game_data.bin")
        self.fields = {k: (v, vs, ve) for k, v, ks, ke, vs, ve in root}
        for need in ("salt", "data", "hash"):
            if need not in self.fields:
                raise ValueError(f"hiányzó gyökérmező: {need}")
        self.salt = self.fields["salt"][0]
        self.data_off = self.fields["data"][1]
        self.data_end = self.fields["data"][2]
        hv = self.fields["hash"]
        self.hash_off = str_content_offset(buf, hv[1])
        self.hash_end = hv[2]

    @property
    def stored_hash(self):
        return self.buf[self.hash_off:self.hash_end].decode()

    @property
    def data(self):
        return self.buf[self.data_off:self.data_end]

    def computed_hash(self):
        return compute_hash(self.data, self.salt)

    def is_valid(self):
        return self.stored_hash == self.computed_hash()

    def items(self):
        """A player.items tömb (pozíciókkal)."""
        player = next(v for k, v, *_ in self.data_sections() if k == "player")
        return next(v for k, v, *_ in player if k == "items")

    def data_sections(self):
        """A data szekciók mező-listája (k, v, ks, ke, vs, ve) sorrendben."""
        return MP(self.buf).read(self.data_off)[0]

    def list_sections(self):
        """(név, típus, darab) a data szekciókról."""
        out = []
        for k, v, ks, ke, vs, ve in self.data_sections():
            if isinstance(v, list) and v and isinstance(v[0], tuple) and len(v[0]) == 6:
                out.append((k, "map", len(v)))
            elif isinstance(v, list):
                out.append((k, "array", len(v)))
            else:
                out.append((k, "scalar", None))
        return out

    # ---- Fa-nézet (368 + 374): útvonalas kibontás, tetszőleges mélység, szín ----

    @staticmethod
    def _is_map(v):
        return isinstance(v, list) and bool(v) and isinstance(v[0], tuple) and len(v[0]) == 6

    @staticmethod
    def _item_label(v):
        """Map-elem rövid neve a 'key' mezőből (pl. player.items elemei)."""
        if Save._is_map(v):
            for k2, v2, *_ in v:
                if k2 == "key" and isinstance(v2, str):
                    return v2
        return None

    @staticmethod
    def _split_path(path):
        """'player.items[3].key' → ['player', 'items', '[3]', 'key'] (üres darab nélkül)."""
        parts = []
        for chunk in path.split("."):
            while "[" in chunk:
                head, _, rest = chunk.partition("[")
                if head:
                    parts.append(head)
                idx, sep, chunk = rest.partition("]")
                if not sep:
                    raise ValueError(f"lezáratlan [ az útvonalban: {path!r}")
                parts.append(f"[{idx}]")
            if chunk:
                parts.append(chunk)
        return parts

    def resolve_node(self, path):
        """Mint resolve_node_pos, csak az értékkel."""
        return self.resolve_node_pos(path)[0]

    def resolve_node_pos(self, path):
        """Útvonal → érték a data-fában. Map-kulcs tartalmazhat pontot (pl.
        currency.balances.soul.common): a leghosszabb egyező kulcsot választja.
        Tömbnél index ([3] vagy .3), map-elemű tömbnél a 'key' mező értéke is
        (player.items.crystal_jar). Üres útvonal = a teljes data.
        Visszaad: (érték, kezdő, vég) — a pozíciók a mentés bájtjaiban."""
        value, vs, ve = MP(self.buf).read(self.data_off)
        parts = self._split_path(path or "")
        walked = []
        i = 0
        while i < len(parts):
            part = parts[i]
            where = ".".join(walked) or "data"
            if self._is_map(value):
                found = None
                for j in range(len(parts), i, -1):
                    if any(p.startswith("[") for p in parts[i:j]):
                        continue
                    cand = ".".join(parts[i:j])
                    for k2, v2, _ks, _ke, vs2, ve2 in value:
                        if str(k2) == cand:
                            found = (cand, (v2, vs2, ve2), j)
                            break
                    if found:
                        break
                if found is None:
                    hint = " (lásd --sections)" if not walked else ""
                    raise MissingPath(f"nincs '{part}' a(z) {where} alatt{hint}")
                cand, (value, vs, ve), i = found
                walked.append(cand)
                continue
            if isinstance(value, list):
                idx = part[1:-1] if part.startswith("[") else part
                if idx.lstrip("-").isdigit():
                    n = int(idx)
                    if not -len(value) <= n < len(value):
                        raise MissingPath(f"{where}: {n} index kívül esik (0..{len(value) - 1})")
                    value, vs, ve = value[n]
                    walked.append(f"[{n}]")
                else:
                    matches = [t for t in value if self._item_label(t[0]) == idx]
                    if not matches:
                        raise MissingPath(f"{where}: nincs '{idx}' kulcsú elem (és nem index)")
                    value, vs, ve = matches[0]
                    walked.append(idx)
                i += 1
                continue
            raise ValueError(f"'{where}' nem bontható tovább (érték: {self._scalar(value)})")
        return value, vs, ve

    def dump_section(self, name, max_depth=2, color=False):
        """Útvonal (szekció vagy mélyebb, pl. player.items) olvasható kibontása.
        max_depth=None: teljes mélység. Sorok listája."""
        if not name:
            raise ValueError("útvonal kell (pl. player vagy player.items)")
        return self.dump_path(name, max_depth, color)

    def dump_path(self, path, max_depth=None, color=False):
        value = self.resolve_node(path)
        lines = []
        paint = _painter(color)
        if self._is_map(value) or isinstance(value, list):
            self._fmt(value, 0, max_depth, "", lines, paint)
        else:
            lines.append(self._scalar_painted(value, paint))
        return lines

    def _summary(self, v, paint):
        if self._is_map(v):
            return paint("meta", f"map({len(v)}) …")
        heads = []
        for item, _, _ in v[:6]:
            if isinstance(item, list):
                heads.append(self._item_label(item) or ("map" if self._is_map(item) else f"array({len(item)})"))
            else:
                heads.append(self._scalar(item))
        more = "" if len(v) <= 6 else f", … (+{len(v) - 6})"
        return paint("meta", f"array({len(v)})") + f" [{', '.join(heads)}{more}]"

    def _inline(self, v, paint):
        """Rövid, csak skalárokat tartalmazó tömb egy sorban, csonkítás nélkül."""
        if not isinstance(v, list) or self._is_map(v) or not v:
            return None
        if any(isinstance(item, list) for item, _, _ in v):
            return None
        plain = ", ".join(self._scalar(item) for item, _, _ in v)
        if len(plain) > 100:
            return None
        return "[" + ", ".join(self._scalar_painted(item, paint) for item, _, _ in v) + "]"

    def _child(self, label, v2, depth, max_depth, prefix, lines, paint):
        """Egy map-mező vagy tömbelem sora(i); label már színezett."""
        if not isinstance(v2, list):
            lines.append(f"{prefix}{label}: {self._scalar_painted(v2, paint)}")
            return
        if not v2:
            lines.append(f"{prefix}{label}: {paint('meta', 'üres')}")
            return
        inline = self._inline(v2, paint)
        if inline is not None:
            lines.append(f"{prefix}{label}: {inline}")
        elif max_depth is not None and depth + 1 >= max_depth:
            lines.append(f"{prefix}{label}: {self._summary(v2, paint)}")
        else:
            lines.append(f"{prefix}{label}:")
            self._fmt(v2, depth + 1, max_depth, prefix + "  ", lines, paint)

    def _fmt(self, v, depth, max_depth, prefix, lines, paint=None):
        paint = paint or _painter(False)
        if self._is_map(v):
            for k2, v2, *_ in v:
                self._child(paint("key", str(k2)), v2, depth, max_depth, prefix, lines, paint)
        elif isinstance(v, list):
            if not v:
                lines.append(f"{prefix}{paint('meta', 'üres')}")
                return
            for i, (item, _, _) in enumerate(v):
                name = self._item_label(item) if isinstance(item, list) else None
                label = paint("meta", f"[{i}]") + (f" {paint('label', name)}" if name else "")
                self._child(label, item, depth, max_depth, prefix, lines, paint)
        else:
            lines.append(f"{prefix}{self._scalar_painted(v, paint)}")

    def _scalar_painted(self, v, paint):
        text = self._scalar(v)
        if v is None:
            return paint("none", text)
        if isinstance(v, bool):
            return paint("bool", text)
        if isinstance(v, (int, float)):
            return paint("num", text)
        if isinstance(v, str):
            return paint("str", text)
        return paint("meta", text)

    @staticmethod
    def _scalar(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, str):
            return repr(v) if len(v) <= 48 else repr(v[:45] + "…")
        if isinstance(v, tuple) and len(v) == 3 and v[0] == "ext":
            return f"ext(0x{v[2].hex()[:16]}…)"
        return repr(v)

    def flatten(self):
        """{útvonal: érték} a teljes data-fából (szekció.mező[.almező…], tömbindexekkel)."""
        out = {}
        for k, v, ks, ke, vs, ve in self.data_sections():
            self._walk(v, str(k), out)
        return out

    @classmethod
    def _walk(cls, value, prefix, out):
        if isinstance(value, list) and value and isinstance(value[0], tuple) and len(value[0]) == 6:
            for k2, v2, *_ in value:
                cls._walk(v2, f"{prefix}.{k2}", out)
        elif isinstance(value, list):
            for i, (item, _, _) in enumerate(value):
                cls._walk(item, f"{prefix}[{i}]", out)
        else:
            out[prefix] = value

    @staticmethod
    def diff(flat_a, flat_b):
        """Két flatten-eredmény különbsége: (útvonal, régi, új, csak_a/csak_b jelzés)."""
        rows = []
        for path in sorted(set(flat_a) | set(flat_b)):
            a, b = flat_a.get(path), flat_b.get(path)
            if path not in flat_b:
                rows.append((path, a, None, "csak_régi"))
            elif path not in flat_a:
                rows.append((path, None, b, "csak_új"))
            elif a != b:
                rows.append((path, a, b, "változott"))
        return rows

    def find_field_path(self, path):
        """Szám-mező (int/float) a fa-nézet útvonalán (374/375): szekció.mező[.almező…],
        tömbindex (.3 vagy [3]), tárgykulcs (player.items.gem_ring.copies), pontot
        tartalmazó kulcs (currency.balances.soul.common). Visszaad (érték, kezdő, vég, kód)."""
        parts = self._split_path(path or "")
        if len(parts) < 2:
            raise ValueError("az útvonal legalább szekció.mező legyen (pl. crystals.geodes_opened_count)")
        value, vs, ve = self.resolve_node_pos(path)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            shown = self._summary(value, _painter(False)) if isinstance(value, list) else self._scalar(value)
            raise ValueError(f"'{path}' nem szám mező (érték: {shown}); csak szám írható")
        return value, vs, ve, self.buf[vs]

    def item_fields(self, item_key):
        """A megadott kulcsú tétel mező-listája (pozíciókkal)."""
        for item, _, _ in self.items():
            if isinstance(item, list):
                d = {k: v for k, v, *_ in item}
                if d.get("key") == item_key:
                    return item
        raise ValueError(f"nincs {item_key!r} tárgy a mentésben (lásd --items)")

    def find_item_int(self, item_key, field):
        """A megadott tétel egy int mezője: (érték, kezdő, vég, kód)."""
        for k, v, ks, ke, vs, ve in self.item_fields(item_key):
            if k == field and isinstance(v, int) and not isinstance(v, bool):
                return v, vs, ve, self.buf[vs]
        raise ValueError(f"a(z) {item_key} tételben nincs {field} int mező")

    def find_jar_counter(self):
        """A crystal_jar Jar-számlálója: (érték, kezdő, vég, kód)."""
        for k, v, ks, ke, vs, ve in self.item_fields(JAR_ITEM):
            if k == "ability_counters":
                for k2, v2, ks2, ke2, vs2, ve2 in v:
                    if k2 == JAR_COUNTER:
                        return v2, vs2, ve2, self.buf[vs2]
        raise ValueError(f"nincs {JAR_COUNTER} számláló")

    def describe(self, item_key=JAR_ITEM):
        try:
            jar = self.find_jar_counter()[0]
        except ValueError:
            jar = None
        try:
            copies = self.find_item_int(item_key, "copies")[0]
        except ValueError:
            copies = None
        try:
            level = self.find_item_int(item_key, "level")[0]
        except ValueError:
            level = None
        try:
            acc_level = self.find_item_int(item_key, "accessory_level")[0]
        except ValueError:
            acc_level = None
        xp = None
        for k, v, *_ in self.item_fields(item_key):
            if k == "accessory_experience":
                xp = v
        return dict(jar=jar, item=item_key, copies=copies, level=level,
                    accessory_level=acc_level, accessory_xp=xp)

    def list_items(self):
        """(key, level, copies) az összes tárgyhoz, hiányzó mező None. """
        out = []
        for item, _, _ in self.items():
            if not isinstance(item, list):
                continue
            d = {}
            for k, v, *_ in item:
                d[k] = v
            key = d.get("key")
            if not isinstance(key, str):
                continue
            level = d.get("level")
            copies = d.get("copies")
            out.append((key, level if isinstance(level, int) else None,
                        copies if isinstance(copies, int) else None))
        return out


# ------------------------------ Byte-sebészet ------------------------------

def patch_int(buf, vs, ve, new_value):
    """Int mező cseréje optimális kódolással; azonos hossznál helyben,
    változó hosszál újraépítéssel. Visszaadja az új puffert."""
    if isinstance(new_value, float):
        raise ValueError("tört érték int mezőn nem engedélyezett")
    if not (-2147483648 <= new_value <= 4294967295):
        raise ValueError("az új érték kívül esik a támogatott tartományon")
    enc = msgpack_write_int(new_value)
    if len(enc) == ve - vs:
        out = bytearray(buf)
        out[vs:ve] = enc
        return bytes(out)
    return bytes(buf[:vs]) + enc + bytes(buf[ve:])


def is_number_spec(text):
    """'N', '+N', '-N', 'N.N', '+N.N' alakok elfogadása (int és tört)."""
    body = text[1:] if text[:1] in "+-" else text
    return bool(body) and body.count(".") <= 1 and body.replace(".", "", 1).isdigit()


def patch_float(buf, vs, ve, new_value):
    """Tört (float32/float64) mező cseréje, az eredeti kódolást megtartva."""
    value = float(new_value)
    code = buf[vs]
    if code == 0xCA:
        enc = b"\xca" + struct.pack(">f", value)
        if struct.unpack(">f", enc[1:])[0] != value:
            raise ValueError(f"a(z) {value!r} érték nem ábrázolható pontosan "
                             "float32-ban (float32 mező)")
    elif code == 0xCB:
        enc = b"\xcb" + struct.pack(">d", value)
    else:
        raise ValueError(f"a mező nem tört típusú (kód 0x{code:02X})")
    if len(enc) == ve - vs:
        out = bytearray(buf)
        out[vs:ve] = enc
        return bytes(out)
    return bytes(buf[:vs]) + enc + bytes(buf[ve:])


def patch_value(buf, vs, ve, new_value):
    """Int vagy tört mező cseréje a mező típusa szerint."""
    if buf[vs] in (0xCA, 0xCB):
        return patch_float(buf, vs, ve, new_value)
    return patch_int(buf, vs, ve, new_value)


def resolve_value(current, spec):
    """'+N' = növelés, '-N' = csökkentés, 'N' = abszolút érték; tört is lehet.

    Int mezőnél az eredmény egész szám legyen (értékében tört specifikáció
    hibát ad; az értékben egész '+2.0' elfogadott és int marad); tört mezőnél
    lebegőpontos az eredmény. A Jar-számláló és a copies sosem negatív.
    """
    text = str(spec).strip()
    relative = text[:1] in "+-"
    body = text[1:] if relative else text
    if not body or body.count(".") > 1 or not body.replace(".", "", 1).isdigit():
        raise ValueError(f"érvénytelen érték: {spec!r} (elfogadott: N, +N, -N, tört is)")
    number = float(body)
    if relative and text[0] == "-":
        number = -number
    new_value = current + number if relative else number
    if new_value < 0:
        raise ValueError(f"az eredmény negatív lenne ({current} + {text})")
    if isinstance(current, float):
        return float(new_value)
    # Int mező: az eredmény TÍPUSRA is int legyen. (A 369-es újítás a
    # float(body) miatt minden értéket lebegőpontosított, és a patch_int
    # elbukott az élő copies/Jar úton — 371-es regresszió javítva.)
    if new_value != int(new_value):
        raise ValueError(f"tört eredmény ({new_value:g}) int mezőn nem engedélyezett")
    return int(new_value)


def finish_save(buf):
    """A patchelt puffer hash-mezőjének újraszámolása; visszaadja a kész fájlt."""
    save = Save(buf)
    new_hash = save.computed_hash()
    out = bytearray(buf)
    if len(new_hash) != save.hash_end - save.hash_off:
        raise ValueError("hash-mező hossz eltér — nem cserélhető helyben")
    out[save.hash_off:save.hash_off + len(new_hash)] = new_hash.encode()
    return bytes(out), new_hash


def parse_batch(text):
    """Csomagfájl sorai → [(útvonal, érték)]. Egy sor lehet 'útvonal érték', vagy az app
    Mentésfájából kimásolt 'make … save-field FIELD=útvonal COUNT=érték'. '#' után megjegyzés."""
    import re
    import shlex
    edits = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            words = shlex.split(line)
        except ValueError as err:
            raise ValueError(f"{number}. sor: {err}")
        named = dict(w.split("=", 1) for w in words if re.match(r"^(FIELD|COUNT)=", w))
        if named:
            if set(named) != {"FIELD", "COUNT"}:
                raise ValueError(f"{number}. sor: FIELD= és COUNT= is kell")
            path, spec = named["FIELD"], named["COUNT"]
        elif len(words) == 2:
            path, spec = words
        else:
            raise ValueError(f"{number}. sor: 'útvonal érték' vagy FIELD=… COUNT=… kell: {raw.strip()!r}")
        if not path or not is_number_spec(spec):
            raise ValueError(f"{number}. sor: érvénytelen útvonal vagy érték: {raw.strip()!r}")
        edits.append((path, spec))
    if not edits:
        raise ValueError("a csomag üres")
    paths = [p for p, _ in edits]
    dupes = sorted({p for p in paths if paths.count(p) > 1})
    if dupes:
        raise ValueError(f"többször szereplő mező: {', '.join(dupes)}")
    return edits


def apply_field_edits(buf, edits, skipped=None):
    """Több szám-mező módosítása EGY lépésben (377). Mezőnként újraolvas, mert egy
    kódolásváltás eltolja a későbbi pozíciókat; bármely hiba esetén kivételt dob, mielőtt
    bármit írnánk. Ha `skipped` egy lista, a mentésben nem létező mezőt (MissingPath)
    nem hibának veszi: (útvonal, ok) kerül bele, és a mező érintetlen marad (378).
    Visszaad: (kész fájl, új hash, [(útvonal, régi, új)])."""
    rows = []
    for path, spec in edits:
        try:
            value, vs, ve, _ = Save(buf).find_field_path(path)
        except MissingPath as err:
            if skipped is None:
                raise
            skipped.append((path, str(err)))
            continue
        new_value = resolve_value(value, spec)
        buf = patch_value(buf, vs, ve, new_value)
        rows.append((path, value, new_value))
    out, new_hash = finish_save(buf)
    final = Save(out)
    if not final.is_valid():
        raise ValueError("belső hiba: a patchelt fájl nem érvényes")
    for path, _, new_value in rows:
        got = final.find_field_path(path)[0]
        if got != new_value or type(got) is not type(new_value):
            raise ValueError(f"belső hiba: {path} = {got!r} a patch után, {new_value!r} helyett")
    return out, new_hash, rows


# ------------------------------- Konténer-műveletek -------------------------------

def die(msg):
    print(f"HIBA: {msg}")
    raise SystemExit(1)


def game_running():
    return subprocess.run(["pgrep", "-x", GAME_PROCESS],
                          capture_output=True).returncode == 0


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def preflight():
    if not os.path.isdir(DOCS):
        die(f"konténer nem elérhető: {DOCS} (Teljes lemezhozzáférés kell)")
    if not os.path.exists(os.path.join(DOCS, "game_data.bin")):
        die("game_data.bin nem található")
    if game_running():
        die("a játék FUT — zárd be előbb, és várd meg a teljes kilépést")


def make_backup():
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-save-edit"
    target = os.path.join(BACKUP_ROOT, stamp)
    os.makedirs(target, exist_ok=True)
    manifest = {}
    for name in ("game_data.bin", "game_data_backup.bin", "game_data_pre_cloud.bin"):
        src = os.path.join(DOCS, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(target, name))
            manifest[name] = sha256(os.path.join(target, name))
    if os.path.exists(PLIST):
        shutil.copy2(PLIST, os.path.join(target, "com.multicastgames.butcher.plist"))
        manifest["com.multicastgames.butcher.plist"] = sha256(
            os.path.join(target, "com.multicastgames.butcher.plist"))
    with open(os.path.join(target, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    print(f"Biztonsági mentés: {target}")
    for k, v in manifest.items():
        print(f"  {k}: sha256={v[:16]}…")
    return target


def write_save_and_align(buf, new_hash):
    path = os.path.join(DOCS, "game_data.bin")
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(buf)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    print(f"game_data.bin írva ({len(buf)} bájt).")
    plist = plistlib.load(open(PLIST, "rb"))
    old_h = plist.get(HASH_KEY)
    plist[HASH_KEY] = new_hash
    plist[UNTRUSTED_KEY] = 0
    tmp = PLIST + ".tmp"
    with open(tmp, "wb") as f:
        plistlib.dump(plist, f, fmt=plistlib.FMT_BINARY)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, PLIST)
    print(f"PlayerPrefs: {HASH_KEY}: {old_h!r} -> {new_hash}")
    print(f"             {UNTRUSTED_KEY}: -> 0")


def cmd_edit(field_name, value_spec, finder, item_key):
    preflight()
    make_backup()
    path = os.path.join(DOCS, "game_data.bin")
    buf = open(path, "rb").read()
    save = Save(buf)

    print(f"\nEredeti állapot: salt={save.salt}")
    print(f"  tárolt hash={save.stored_hash}")
    print(f"  számolt hash={save.computed_hash()}")
    if not save.is_valid():
        die("az eredeti fájl hash-e NEM érvényes — ha a játék betöltötte, az új "
            "verzió más hash-kulcsot használhat; próbáld --secret-tel")
    print("  -> érvényes ✓")

    try:
        value, vs, ve, code = finder(save)
    except ValueError as err:
        die(str(err))
    label = f"{field_name} [{item_key}]"
    print(f"\n{label}: érték={value}, offset=0x{vs:X}, kód=0x{code:02X} ({ve-vs} bájt)")
    try:
        new_value = resolve_value(value, value_spec)
    except ValueError as err:
        die(str(err))
    patched = patch_value(buf, vs, ve, new_value)
    mode = "helyben" if len(patched) == len(buf) else f"újraépítés ({len(buf)}->{len(patched)} bájt)"
    print(f"  új érték: {new_value} — {mode}")
    out, new_hash = finish_save(patched)
    final = Save(out)
    if not final.is_valid():
        die("belső hiba: a patchelt fájl nem érvényes")
    got = finder(final)[0]
    if got != new_value:
        die(f"belső hiba: az érték {got} a patch után, {new_value} helyett")
    print(f"  új hash={new_hash} — patchelt fájl érvényes ✓")
    write_save_and_align(out, new_hash)
    print(f"""
KÉSZ. Indítsd el a játékot, ellenőrizd, hogy {new_value}-e az érték ({value} volt),
hagyj időt a mentésnek és szinkronnak, majd zárd be és futtasd --check-et.
Visszaállítás: --revert""")


def cmd_batch(batch_path, dry_run=False):
    """Csomag: több mező egy írással, egy backuppal (377). --dry-run: csak kiírja."""
    try:
        edits = parse_batch(open(batch_path, encoding="utf-8").read())
    except OSError as err:
        die(f"a csomagfájl nem olvasható: {err}")
    except ValueError as err:
        die(f"{batch_path}: {err}")
    if not dry_run:
        preflight()
    path = os.path.join(DOCS, "game_data.bin")
    if not os.path.exists(path):
        die("game_data.bin nem található")
    buf = open(path, "rb").read()
    if not Save(buf).is_valid():
        die("az eredeti fájl hash-e NEM érvényes — próbáld --secret-tel")
    for edit_path, _ in edits:
        note = risky_note(edit_path)
        if note:
            print(f"FIGYELEM ({edit_path}): {note}")
    skipped = []
    try:
        out, new_hash, rows = apply_field_edits(buf, edits, skipped)
    except ValueError as err:
        die(f"semmi nem íródott: {err}")
    print(f"Csomag: {os.path.basename(batch_path)} — {len(rows)} mező"
          + (f", {len(skipped)} átugorva" if skipped else ""))
    for edit_path, old, new in rows:
        mark = "" if old != new else "  (változatlan)"
        print(f"  {edit_path}: {old} -> {new}{mark}")
    for edit_path, reason in skipped:
        print(f"  {edit_path}: átugorva — {reason}")
    if not any(old != new or type(old) is not type(new) for _, old, new in rows):
        print("Nincs mit módosítani: semmi nem íródott.")
        return
    if dry_run:
        print("Próba (--dry-run): semmi nem íródott.")
        return
    make_backup()
    write_save_and_align(out, new_hash)
    print(f"""KÉSZ: egy írás, egy backup, új hash={new_hash}.
Indítsd el a játékot, és hagyd, hogy elmentse az állapotot. Ellenőrzés: make save-diff,
visszavonás: make save-revert.""")


def cmd_sections():
    path = os.path.join(DOCS, "game_data.bin")
    if not os.path.exists(path):
        die("game_data.bin nem található")
    save = Save(open(path, "rb").read())
    rows = save.list_sections()
    print(f"A mentés data szekciói ({len(rows)}):")
    for name, kind, count in rows:
        extra = f"({count})" if count is not None else ""
        print(f"  {name:24} {kind}{extra}")
    print("\nKibontás: make save-section SECTION=<név> (vagy --section <név>)")


def cmd_section(name, depth, color=None):
    """Útvonal kibontása; depth=None → teljes mélység, name=None → teljes data."""
    path = os.path.join(DOCS, "game_data.bin")
    if not os.path.exists(path):
        die("game_data.bin nem található")
    save = Save(open(path, "rb").read())
    try:
        lines = save.dump_path(name or "", max_depth=depth, color=want_color(color))
    except ValueError as err:
        die(str(err))
    title = name or "teljes mentés"
    print(f"[{title}] (mélység: {'teljes' if depth is None else depth}):")
    for line in lines:
        print(f"  {line}")


def cmd_check(item_key):
    path = os.path.join(DOCS, "game_data.bin")
    if not os.path.exists(path):
        die("game_data.bin nem található")
    buf = open(path, "rb").read()
    save = Save(buf)
    print(f"game_data.bin ({len(buf)} bájt, sha256={sha256(path)[:16]}…)")
    print(f"  salt={save.salt}")
    print(f"  tárolt hash={save.stored_hash}")
    print(f"  számolt hash={save.computed_hash()}")
    print(f"  -> {'ÉRVÉNYES ✓' if save.is_valid() else 'ELTÉR ✗'}")
    try:
        info = save.describe(item_key)
        print(f"  {item_key}: copies={info['copies']}, level={info['level']}, "
              f"accessory_level={info['accessory_level']}, "
              f"accessory_xp={info['accessory_xp']}")
    except ValueError as err:
        print(f"  {item_key}: {err}")
    if item_key != JAR_ITEM:
        try:
            print(f"  {JAR_ITEM}: Jar-számláló={save.find_jar_counter()[0]}")
        except ValueError:
            pass
    else:
        print(f"  crystal_jar: Jar-számláló={save.describe()['jar']}")
    if os.path.exists(PLIST):
        plist = plistlib.load(open(PLIST, "rb"))
        print(f"PlayerPrefs {HASH_KEY} = {plist.get(HASH_KEY)!r}")
        print(f"PlayerPrefs {UNTRUSTED_KEY} = {plist.get(UNTRUSTED_KEY)!r}")
    for name in ("game_data_backup.bin", "game_data_pre_cloud.bin", "game_data_corrupted.bin"):
        p = os.path.join(DOCS, name)
        if os.path.exists(p):
            print(f"  {name}: létezik ({os.path.getsize(p)} bájt, módosítva: "
                  f"{datetime.datetime.fromtimestamp(os.path.getmtime(p)):%H:%M:%S})")


def cmd_items():
    path = os.path.join(DOCS, "game_data.bin")
    if not os.path.exists(path):
        die("game_data.bin nem található")
    save = Save(open(path, "rb").read())
    rows = save.list_items()
    print(f"Tárgyak a mentésben ({len(rows)}):")
    for key, level, copies in rows:
        print(f"  {key:32} level={str(level):>4}  copies={str(copies):>4}")


def list_backups():
    if not os.path.isdir(BACKUP_ROOT):
        return []
    return sorted(d for d in os.listdir(BACKUP_ROOT)
                  if d.endswith(("save-edit", "jar-361-consistent")))


def pick_backup(name=None):
    """Biztonsági mentés kiválasztása: 'latest'/None = legutóbbi; egyébként
    pontos név vagy előtag. Visszaadja a mappa útvonalát."""
    candidates = list_backups()
    if not candidates:
        raise ValueError("nincs visszaállítható biztonsági mentés")
    if not name or name == "latest":
        return os.path.join(BACKUP_ROOT, candidates[-1])
    matches = [d for d in candidates if d == name or d.startswith(name)]
    if not matches:
        tail = ", ".join(candidates[-5:])
        raise ValueError(f"nincs ilyen mentés: {name} (elérhetők utolsók: {tail})")
    return os.path.join(BACKUP_ROOT, matches[-1])


def cmd_diff(backup_name):
    cur_path = os.path.join(DOCS, "game_data.bin")
    if not os.path.exists(cur_path):
        die("game_data.bin nem található")
    try:
        backup_dir = pick_backup(backup_name)
    except ValueError as err:
        die(str(err))
    old_path = os.path.join(backup_dir, "game_data.bin")
    if not os.path.exists(old_path):
        die(f"a mentésben nincs game_data.bin: {backup_dir}")
    old = Save(open(old_path, "rb").read())
    new = Save(open(cur_path, "rb").read())
    rows = Save.diff(old.flatten(), new.flatten())
    changed = [r for r in rows if r[3] == "változott"]
    only_old = [r for r in rows if r[3] == "csak_régi"]
    only_new = [r for r in rows if r[3] == "csak_új"]
    print(f"Összehasonlítás (régiben -> új, azaz backup -> mostani):")
    print(f"  mentés: {backup_dir}")
    print(f"  {len(changed)} mező változott, {len(only_old)} csak a régiben, "
          f"{len(only_new)} csak az újban\n")
    for path, a, b, kind in rows:
        if kind == "változott":
            print(f"  ~ {path}: {Save._scalar(a)} -> {Save._scalar(b)}")
        elif kind == "csak_régi":
            print(f"  - {path}: {Save._scalar(a)} (eltűnt)")
        else:
            print(f"  + {path}: {Save._scalar(b)} (új)")


def cmd_revert(backup_name=None):
    if game_running():
        die("a játék fut — zárd be előbb")
    try:
        src = pick_backup(backup_name)
    except ValueError as err:
        die(str(err))
    print(f"Visszaállítás innen: {src}")
    for name in ("game_data.bin", "game_data_backup.bin", "game_data_pre_cloud.bin",
                 "com.multicastgames.butcher.plist"):
        s = os.path.join(src, name)
        if os.path.exists(s):
            dst = PLIST if name.endswith(".plist") else os.path.join(DOCS, name)
            shutil.copy2(s, dst + ".reverting")
            os.replace(dst + ".reverting", dst)
            print(f"  {name} visszaállítva")
    print("Kész — ellenőrizd --check-kel. A felhő felülírása ellenére indulás "
          "után hagyd, hogy a játék újat mentsen és feltöltsön (365).")


if __name__ == "__main__":
    args = sys.argv[1:]
    item_key = JAR_ITEM
    depth = 2
    if "--item" in args:
        i = args.index("--item")
        if i + 1 >= len(args):
            die("--item után tárgykulcs kell (pl. --item gem_ring; lista: --items)")
        item_key = args[i + 1]
        if not item_key or item_key.startswith("--"):
            die("üres vagy érvénytelen tárgykulcs")
        args = args[:i] + args[i + 2:]
    if "--depth" in args:
        i = args.index("--depth")
        raw = args[i + 1] if i + 1 < len(args) else ""
        if raw in ("all", "0"):
            depth = None
        elif raw.isdigit():
            depth = int(raw)
        else:
            die("--depth után pozitív szám vagy 'all' kell")
        args = args[:i] + args[i + 2:]
    color = None
    for flag, val in (("--color", True), ("--no-color", False)):
        if flag in args:
            color = val
            args = [a for a in args if a != flag]
    if "--secret" in args:
        i = args.index("--secret")
        if i + 1 >= len(args):
            die("--secret után kulcs kell")
        _bsh.SECRET = args[i + 1].encode()
        args = args[:i] + args[i + 2:]
    dry_run = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    modes = ("--check", "--items", "--sections", "--section", "--tree", "--set-field", "--batch",
             "--diff", "--jar", "--copies", "--revert")
    if not args or args[0] not in modes:
        print(__doc__)
        raise SystemExit(0)
    mode = args[0]
    rest = args[1:]
    if mode == "--check":
        if rest:
            die("--check nem vár további paramétert")
        cmd_check(item_key)
    elif mode == "--items":
        if rest:
            die("--items nem vár további paramétert")
        cmd_items()
    elif mode == "--sections":
        if rest:
            die("--sections nem vár további paramétert")
        cmd_sections()
    elif mode == "--section":
        if len(rest) != 1:
            die("--section után pontosan egy útvonal kell (pl. player vagy player.items; lista: --sections)")
        cmd_section(rest[0], depth, color)
    elif mode == "--tree":
        if len(rest) > 1:
            die("--tree legfeljebb egy útvonalat vár (alap: a teljes mentés)")
        tree_depth = depth if "--depth" in sys.argv else None
        cmd_section(rest[0] if rest else None, tree_depth, color)
    elif mode == "--diff":
        if len(rest) > 1:
            die("--diff legfeljebb egy mentésnevet vár (alap: legutóbbi)")
        cmd_diff(rest[0] if rest else None)
    elif mode == "--revert":
        if len(rest) > 1:
            die("--revert legfeljebb egy mentésnevet vár (alap: legutóbbi)")
        cmd_revert(rest[0] if rest else None)
    elif mode == "--batch":
        if len(rest) != 1:
            die("--batch után pontosan egy csomagfájl kell (pl. save-batches/napi-procok.txt)")
        cmd_batch(rest[0], dry_run)
    elif mode == "--set-field":
        if len(rest) != 2 or not is_number_spec(rest[1]):
            die("--set-field után útvonal és szám kell (pl. --set-field crystals.geodes_opened_count +1)")
        path_spec = rest[0]
        note = risky_note(path_spec)
        if note:
            print(f"FIGYELEM: {note}")
        cmd_edit(f"mező", rest[1],
                 lambda s, p=path_spec: s.find_field_path(p), path_spec)
    else:
        if len(rest) != 1 or not is_number_spec(rest[0]):
            die(f"{mode} után pontosan egy szám kell (pl. {mode} 5, {mode} +1)")
        if mode == "--jar":
            cmd_edit("Jar-számláló (ability_counters)", rest[0],
                     Save.find_jar_counter, JAR_ITEM)
        else:
            cmd_edit(f"copies (példányszám)", rest[0],
                     lambda s, ik=item_key: s.find_item_int(ik, "copies"), item_key)
