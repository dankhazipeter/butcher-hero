"""Offline mentésszerkesztő tesztek; szintetikus adat, személyes mentés nincs.

A scripts/butcher-save-edit.py (364–367) magját rögzíti: tárgyválasztás
(--item), Jar-számláló és copies keresése, int-mező csere minden kódolási
átmeneten, hash-újraszámolás a testvér butcher-save-hash.py receptjével.
"""
import importlib.util
import os
import re
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bse = load("butcher_save_edit", ROOT / "scripts" / "butcher-save-edit.py")
bsh = bse._bsh  # a receptmodul (butcher-save-hash)


def key(text):
    b = text.encode()
    if len(b) < 32:
        return bytes([0xA0 | len(b)]) + b
    if len(b) < 256:
        return b"\xd9" + bytes([len(b)]) + b
    return b"\xda" + struct.pack(">H", len(b)) + b


def build_item(item_key, copies, jar_value):
    """Tárgytétel a gem_ring/crystal_jar séma szerint (9 mező)."""
    out = bytearray(bytes([0x80 | 9]))  # fixmap(9)
    out += key("key") + key(item_key)
    out += key("level") + bse.msgpack_write_int(2)
    out += key("copies") + bse.msgpack_write_int(copies)
    out += key("evolved") + b"\xc2"
    out += key("accessory_level") + bse.msgpack_write_int(6)
    out += key("accessory_experience") + b"\xcb" + struct.pack(">d", 7500.0)
    out += key("inheritance_upgrades") + bse.msgpack_write_int(0)
    counters = bytearray(bytes([0x82]))
    counters += key(f"accessory_{item_key}_ability_1|first_proc_attempts") + bse.msgpack_write_int(-1)
    if jar_value is not None:
        counters += key(f"accessory_{item_key}_ability_1") + bse.msgpack_write_int(jar_value)
    else:
        counters += key(f"accessory_{item_key}_ability_2|first_proc_attempts") + bse.msgpack_write_int(-1)
    out += key("ability_counters") + bytes(counters)
    out += key("accessory_cap_notice_level") + bse.msgpack_write_int(6)
    return bytes(out)


def build_save(salt, jar_copies, gem_copies, jar_value=360, vip_points=3350,
               geode=100, red_souls=5, vip_value=3350.0, f32=1.5):
    items = (bytes([0x92]) +                                  # array(2)
             build_item("crystal_jar", jar_copies, jar_value) +
             build_item("gem_ring", gem_copies, None))
    vip = (bytes([0x82]) + key("points") + bse.msgpack_write_int(vip_points)
           + key("level") + bse.msgpack_write_int(5))
    currency = (bytes([0x81]) + key("geode") + bse.msgpack_write_int(geode))
    events = (bytes([0x82]) + key("currencies") +
              bytes([0x81]) + key("red") + bse.msgpack_write_int(red_souls)
              + key("soul.common") + bse.msgpack_write_int(7))   # pontos kulcs (374)
    user = (bytes([0x82]) + key("in_apps_bought_value_in_rewarded")
            + b"\xcb" + struct.pack(">d", vip_value)
            + key("f32_field") + b"\xca" + struct.pack(">f", f32))
    data = (bytes([0x85]) +                                    # map(5)
            key("player") + bytes([0x81]) + key("items") + items +
            key("vip") + vip +
            key("currency") + currency +
            key("events") + events +
            key("user") + user)
    root = bytearray(b"\x85")
    root += key("version") + b"\xd2" + struct.pack(">i", 2)
    root += key("salt") + b"\xd3" + struct.pack(">q", salt)
    root += key("time") + b"\xd7\xff" + b"\x00" * 8
    root += key("data") + data
    h = bsh.compute_hash(data, salt)
    root += key("hash") + b"\xd9" + bytes([len(h)]) + h.encode()
    return bytes(root)


class FinderTests(unittest.TestCase):
    def test_item_selection(self):
        buf = build_save(-853994833, jar_copies=3, gem_copies=0)
        save = bse.Save(buf)
        self.assertEqual(save.find_item_int("crystal_jar", "copies")[0], 3)
        self.assertEqual(save.find_item_int("gem_ring", "copies")[0], 0)
        self.assertEqual(save.find_jar_counter()[0], 360)
        info = save.describe("gem_ring")
        self.assertEqual((info["copies"], info["level"], info["accessory_xp"]),
                         (0, 2, 7500.0))
        self.assertEqual(info["jar"], 360)

    def test_unknown_item_raises(self):
        buf = build_save(530690136, jar_copies=0, gem_copies=5, jar_value=7)
        save = bse.Save(buf)
        with self.assertRaises(ValueError):
            save.find_item_int("nincs_ilyen", "copies")
        with self.assertRaises(ValueError):
            save.find_item_int("gem_ring", "nincs_mezo")

    def test_list_items(self):
        buf = build_save(1742030218, jar_copies=1, gem_copies=0, jar_value=10)
        rows = bse.Save(buf).list_items()
        self.assertEqual(rows, [("crystal_jar", 2, 1), ("gem_ring", 2, 0)])

    def test_synthetic_save_is_valid(self):
        buf = build_save(530690136, jar_copies=0, gem_copies=0, jar_value=7)
        self.assertTrue(bse.Save(buf).is_valid())


class PatchTests(unittest.TestCase):
    def patch_and_check(self, salt, item, jar_copies, gem_copies, jar,
                        new_value, field):
        buf = build_save(salt, jar_copies, gem_copies, jar)
        save = bse.Save(buf)

        def finder(s):
            if field == "jar":
                return s.find_jar_counter()
            return s.find_item_int(item, "copies")

        value, vs, ve, code = finder(save)
        patched = bse.patch_int(buf, vs, ve, new_value)
        out, new_hash = bse.finish_save(patched)
        final = bse.Save(out)
        self.assertTrue(final.is_valid(), "a patchelt mentés hash-e érvényes")
        self.assertEqual(finder(final)[0], new_value)
        # a MÁSIK tárgy és mező változatlan marad
        other_item = "gem_ring" if item == "crystal_jar" else "crystal_jar"
        self.assertEqual(final.find_item_int(other_item, "copies")[0],
                         gem_copies if item == "crystal_jar" else jar_copies)
        if field == "copies":
            self.assertEqual(final.find_jar_counter()[0], jar)
        self.assertEqual(bsh.compute_hash(final.data, final.salt), final.stored_hash)
        return len(buf), len(out), code

    def test_jar_in_place_same_width(self):
        old, new, _ = self.patch_and_check(-853994833, "crystal_jar", 0, 0, 360, 500, "jar")
        self.assertEqual(old, new)

    def test_jar_encoding_growth(self):
        old, new, _ = self.patch_and_check(-853994833, "crystal_jar", 0, 0, 7, 350, "jar")
        self.assertEqual(new, old + 2)

    def test_jar_encoding_shrink(self):
        old, new, _ = self.patch_and_check(-853994833, "crystal_jar", 0, 0, 360, 5, "jar")
        self.assertEqual(new, old - 2)

    def test_jar_uint32(self):
        old, new, _ = self.patch_and_check(-853994833, "crystal_jar", 0, 0, 360, 70000, "jar")
        self.assertEqual(new, old + 2)

    def test_copies_in_place(self):
        old, new, _ = self.patch_and_check(1742030218, "crystal_jar", 0, 4, 10, 5, "copies")
        self.assertEqual(old, new)

    def test_copies_growth(self):
        old, new, _ = self.patch_and_check(1742030218, "crystal_jar", 0, 4, 10, 300, "copies")
        self.assertEqual(new, old + 2)

    def test_copies_uint16_to_uint32(self):
        old, new, _ = self.patch_and_check(1742030218, "crystal_jar", 350, 0, 10, 70000, "copies")
        self.assertEqual(new, old + 2)

    def test_gem_ring_copies_edit(self):
        old, new, _ = self.patch_and_check(1742030218, "gem_ring", 2, 0, 10, 1, "copies")
        self.assertEqual(old, new)

    def test_gem_ring_copies_growth(self):
        old, new, _ = self.patch_and_check(1742030218, "gem_ring", 2, 5, 10, 300, "copies")
        self.assertEqual(new, old + 2)


class FieldPathTests(unittest.TestCase):
    def setUp(self):
        self.buf = build_save(1742030218, 2, 1, 10, vip_points=3350,
                              geode=100, red_souls=5)
        self.save = bse.Save(self.buf)

    def test_list_sections(self):
        rows = dict((name, (kind, count)) for name, kind, count in
                    self.save.list_sections())
        self.assertEqual(rows["vip"], ("map", 2))
        self.assertEqual(rows["currency"], ("map", 1))
        self.assertEqual(rows["player"], ("map", 1))

    def test_dump_section(self):
        lines = self.save.dump_section("vip")
        self.assertTrue(any("points: 3350" in ln for ln in lines))
        self.assertTrue(any("level: 5" in ln for ln in lines))
        with self.assertRaises(ValueError):
            self.save.dump_section("nincs_ilyen")

    def test_find_field_paths(self):
        self.assertEqual(self.save.find_field_path("vip.points")[0], 3350)
        self.assertEqual(self.save.find_field_path("currency.geode")[0], 100)
        self.assertEqual(self.save.find_field_path("events.currencies.red")[0], 5)

    def test_path_guards(self):
        with self.assertRaises(ValueError):
            self.save.find_field_path("vip")                # túl rövid útvonal
        with self.assertRaises(ValueError):
            self.save.find_field_path("nincs.points")       # nincs szekció
        with self.assertRaises(ValueError):
            self.save.find_field_path("vip.nincs")          # nincs mező
        with self.assertRaises(ValueError):
            self.save.find_field_path("vip.points.még")     # int végű útvonalra lépés

    def test_set_field_patch_flow(self):
        value, vs, ve, code = self.save.find_field_path("vip.points")
        patched = bse.patch_int(self.buf, vs, ve, value + 100)
        out, new_hash = bse.finish_save(patched)
        final = bse.Save(out)
        self.assertTrue(final.is_valid())
        self.assertEqual(final.find_field_path("vip.points")[0], 3450)
        # a többi szekció érintetlen
        self.assertEqual(final.find_field_path("currency.geode")[0], 100)
        self.assertEqual(final.find_jar_counter()[0], 10)
        self.assertEqual(final.find_item_int("gem_ring", "copies")[0], 1)

    def test_set_field_relative_and_encoding(self):
        value, vs, ve, code = self.save.find_field_path("events.currencies.red")
        self.assertEqual(bse.resolve_value(value, "+995"), 1000)
        patched = bse.patch_int(self.buf, vs, ve, 1000)     # fixnum -> uint16
        out, _ = bse.finish_save(patched)
        final = bse.Save(out)
        self.assertTrue(final.is_valid())
        self.assertEqual(final.find_field_path("events.currencies.red")[0], 1000)
        self.assertEqual(len(out), len(self.buf) + 2)       # fixnum(1) -> uint16(3)


class FloatFieldTests(unittest.TestCase):
    def setUp(self):
        self.buf = build_save(1742030218, 2, 1, 10)
        self.save = bse.Save(self.buf)

    def test_find_float_field(self):
        value, vs, ve, code = self.save.find_field_path(
            "user.in_apps_bought_value_in_rewarded")
        self.assertEqual(value, 3350.0)
        self.assertEqual(code, 0xCB)               # float64
        value, vs, ve, code = self.save.find_field_path("user.f32_field")
        self.assertEqual(value, 1.5)
        self.assertEqual(code, 0xCA)               # float32

    def test_patch_float64_relative(self):
        value, vs, ve, code = self.save.find_field_path(
            "user.in_apps_bought_value_in_rewarded")
        new_value = bse.resolve_value(value, "+100")
        patched = bse.patch_value(self.buf, vs, ve, new_value)
        out, _ = bse.finish_save(patched)
        final = bse.Save(out)
        self.assertTrue(final.is_valid())
        got, _, _, code = final.find_field_path("user.in_apps_bought_value_in_rewarded")
        self.assertEqual(got, 3450.0)
        self.assertEqual(code, 0xCB)               # a kódolás változatlan
        self.assertEqual(len(out), len(self.buf))  # helyben, azonos szélesség
        # a többi érintetlen
        self.assertEqual(final.find_field_path("currency.geode")[0], 100)
        self.assertEqual(final.find_jar_counter()[0], 10)

    def test_patch_float32_and_precision_guard(self):
        value, vs, ve, _ = self.save.find_field_path("user.f32_field")
        patched = bse.patch_value(self.buf, vs, ve, 7.5)      # float32-ben pontos
        out, _ = bse.finish_save(patched)
        got, _, _, code = bse.Save(out).find_field_path("user.f32_field")
        self.assertEqual((got, code), (7.5, 0xCA))
        with self.assertRaises(ValueError):                   # float32-ben nem ábrázolható
            bse.patch_value(self.buf, vs, ve, 3450.7)

    def test_int_field_rejects_fraction_spec(self):
        with self.assertRaises(ValueError):
            bse.resolve_value(100, "+2.5")          # tört spec int mezőn
        with self.assertRaises(ValueError):
            bse.patch_int(self.buf, 0, 1, 2.5)      # tört érték int patch-en

    def test_resolve_value_fraction_forms(self):
        self.assertEqual(bse.resolve_value(3350.0, "+100.0"), 3450.0)
        self.assertEqual(bse.resolve_value(3350.0, "3450.0"), 3450.0)
        self.assertEqual(bse.resolve_value(3350.0, "+0.5"), 3350.5)
        self.assertEqual(bse.resolve_value(3350.0, "+100"), 3450.0)  # int delta floaton
        self.assertEqual(bse.resolve_value(10, "-5"), 5)
        with self.assertRaises(ValueError):
            bse.resolve_value(0.5, "-1")            # negatív eredmény
        with self.assertRaises(ValueError):
            bse.resolve_value(10, "abc")


class FlattenDiffTests(unittest.TestCase):
    def setUp(self):
        self.a = bse.Save(build_save(1742030218, 2, 1, 10))

    def test_flatten_paths(self):
        flat = self.a.flatten()
        self.assertIn("user.in_apps_bought_value_in_rewarded", flat)
        self.assertEqual(flat["user.in_apps_bought_value_in_rewarded"], 3350.0)
        self.assertIn("player.items[0].copies", flat)
        self.assertEqual(flat["player.items[1].key"], "gem_ring")
        self.assertIn("events.currencies.red", flat)
        self.assertIn("vip.points", flat)

    def test_diff_detects_single_change(self):
        value, vs, ve, _ = self.a.find_field_path("vip.points")
        b_buf = bse.patch_value(self.a.buf, vs, ve, 999)
        b = bse.Save(b_buf)
        rows = bse.Save.diff(self.a.flatten(), b.flatten())
        self.assertEqual(rows, [("vip.points", 3350, 999, "változott")])

    def test_diff_detects_appearance_and_disappearance(self):
        # egy mező "eltűnése": a másik mentésben más értékkel/kulccsal építünk
        b = bse.Save(build_save(11, 2, 1, 10, geode=250))
        rows = dict((path, row) for row in
                    bse.Save.diff(self.a.flatten(), b.flatten())
                    for path in [row[0]])
        self.assertIn("currency.geode", rows)
        self.assertEqual(rows["currency.geode"][3], "változott")


class LivePathRegressionTests(unittest.TestCase):
    """Az ÉLŐ ÚT regresszió-őrzője (371). A 369-es float-újítás a
    resolve_value-t úgy alakította, hogy int mezőknél is lebegőpontos
    eredmény született, és a patch_int elbukott — a korábban működő
    copies/Jar/set-field szerkesztés élőben elromlott (mythic_hammer
    +2, 2026-11-21). Ezek a tesztek az ÉLŐ ÚTAT (resolve_value ->
    patch_value -> finish_save) futtatják minden forgatókönyvre, és
    TÍPUST is ellenőriznek: az assertEqual önmagában elrejti az
    int/float cserét (Pythonban 8 == 8.0)."""

    def setUp(self):
        self.buf = build_save(1742030218, 5, 1, 10)

    def test_item_copies_live_path_stays_int(self):
        for spec, expected in (("+2", 7), ("-3", 2), ("350", 350), ("+1", 6), ("+2.0", 7)):
            buf = self.buf
            save = bse.Save(buf)
            value, vs, ve, _ = save.find_item_int("crystal_jar", "copies")
            new_value = bse.resolve_value(value, spec)
            self.assertIsInstance(new_value, int, f"int mező int eredményt vár: {spec}")
            self.assertEqual(new_value, expected)
            out, _ = bse.finish_save(bse.patch_value(buf, vs, ve, new_value))
            final = bse.Save(out)
            self.assertTrue(final.is_valid(), f"érvényes patchelt mentő: {spec}")
            self.assertEqual(final.find_item_int("crystal_jar", "copies")[0], expected)

    def test_jar_counter_live_path_stays_int(self):
        for spec, expected in (("+1", 11), ("500", 500), ("-2", 8)):
            save = bse.Save(self.buf)
            value, vs, ve, _ = save.find_jar_counter()
            new_value = bse.resolve_value(value, spec)
            self.assertIsInstance(new_value, int)
            out, _ = bse.finish_save(bse.patch_value(self.buf, vs, ve, new_value))
            final = bse.Save(out)
            self.assertTrue(final.is_valid())
            self.assertEqual(final.find_jar_counter()[0], expected)

    def test_set_field_int_live_path_stays_int(self):
        save = bse.Save(self.buf)
        value, vs, ve, _ = save.find_field_path("vip.points")
        new_value = bse.resolve_value(value, "+100")
        self.assertIsInstance(new_value, int)          # 3350 + 100 -> 3450 (int)
        out, _ = bse.finish_save(bse.patch_value(self.buf, vs, ve, new_value))
        final = bse.Save(out)
        self.assertTrue(final.is_valid())
        self.assertEqual(final.find_field_path("vip.points")[0], 3450)

    def test_float_live_path_stays_float(self):
        save = bse.Save(self.buf)
        value, vs, ve, _ = save.find_field_path("user.in_apps_bought_value_in_rewarded")
        new_value = bse.resolve_value(value, "+500")
        self.assertIsInstance(new_value, float)        # 3350.0 + 500 -> 3850.0
        out, _ = bse.finish_save(bse.patch_value(self.buf, vs, ve, new_value))
        final = bse.Save(out)
        self.assertTrue(final.is_valid())
        got, _, _, code = final.find_field_path("user.in_apps_bought_value_in_rewarded")
        self.assertEqual((got, code), (3850.0, 0xCB))

    def test_fraction_result_on_int_field_raises(self):
        save = bse.Save(self.buf)
        value, _, _, _ = save.find_item_int("crystal_jar", "copies")
        with self.assertRaises(ValueError):
            bse.resolve_value(value, "+2.5")           # értékben tört int mezőn


class RiskyNoteTests(unittest.TestCase):
    def test_known_risky_field(self):
        note = bse.risky_note("user.in_apps_bought_value_in_rewarded")
        self.assertIsNotNone(note)
        self.assertIn("VIP-szintet", note)
        self.assertIn("5000", note)   # 371: korrigált szöveg, téves incidens nélkül

    def test_timestamp_like(self):
        self.assertIsNotNone(bse.risky_note("user.install_time"))
        self.assertIsNotNone(bse.risky_note("player.unstack_cooldown_ts"))
        self.assertIsNotNone(bse.risky_note("version"))

    def test_safe_field(self):
        self.assertIsNone(bse.risky_note("vip.points"))
        self.assertIsNone(bse.risky_note("player.items[0].copies"))


class PickBackupTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.temp = tempfile.TemporaryDirectory(prefix="butcher-backup-test-")
        self.addCleanup(self.temp.cleanup)
        self.old_root = bse.BACKUP_ROOT
        bse.BACKUP_ROOT = self.temp.name
        for name in ("20261120-161004-save-edit", "20261121-074105-save-edit",
                     "20261114-223919-jar-361-consistent"):
            os.makedirs(os.path.join(self.temp.name, name), exist_ok=True)

    def tearDown(self):
        bse.BACKUP_ROOT = self.old_root

    def test_latest_and_exact_and_prefix(self):
        self.assertTrue(bse.pick_backup().endswith("20261121-074105-save-edit"))
        self.assertTrue(bse.pick_backup("20261120-161004-save-edit")
                        .endswith("20261120-161004-save-edit"))
        self.assertTrue(bse.pick_backup("20261114-2239")
                        .endswith("jar-361-consistent"))
        with self.assertRaises(ValueError):
            bse.pick_backup("nem-letezo")


class ResolveValueTests(unittest.TestCase):
    def test_relative_and_absolute(self):
        self.assertEqual(bse.resolve_value(7, "+1"), 8)
        self.assertEqual(bse.resolve_value(7, "+3"), 10)
        self.assertEqual(bse.resolve_value(10, "-1"), 9)
        self.assertEqual(bse.resolve_value(10, "350"), 350)
        self.assertEqual(bse.resolve_value(0, "+1"), 1)

    def test_guards(self):
        with self.assertRaises(ValueError):
            bse.resolve_value(3, "-5")          # negatív eredmény
        with self.assertRaises(ValueError):
            bse.resolve_value(3, "abc")         # nem szám
        with self.assertRaises(ValueError):
            bse.resolve_value(3, "+x")          # nem szám relatív jelzésnél


class PatchIntGuardTests(unittest.TestCase):
    def test_rejects_out_of_range(self):
        with self.assertRaises(ValueError):
            bse.patch_int(b"\x00" * 16, 0, 1, 2**33)
        with self.assertRaises(ValueError):
            bse.patch_int(b"\x00" * 16, 0, 1, -2**31 - 1)


class TreeViewTests(unittest.TestCase):
    """374: útvonalas, teljes mélységű, színezhető fa-nézet (csak olvasás)."""

    def setUp(self):
        self.save = bse.Save(build_save(1742030218, 2, 1, 10))

    def test_resolve_paths_into_arrays_and_by_item_key(self):
        items = self.save.resolve_node("player.items")
        self.assertEqual(len(items), 2)
        for path in ("player.items.gem_ring", "player.items[1]", "player.items.1",
                     "player.items.-1"):
            node = self.save.resolve_node(path)
            self.assertEqual(bse.Save._item_label(node), "gem_ring", path)
        self.assertEqual(self.save.resolve_node(
            "player.items.crystal_jar.ability_counters.accessory_crystal_jar_ability_1"), 10)

    def test_resolve_map_keys_that_contain_dots(self):
        self.assertEqual(self.save.resolve_node("events.soul.common"), 7)
        self.assertEqual(self.save.resolve_node("events.currencies.red"), 5)

    def test_resolve_errors_are_specific(self):
        for path, fragment in (("nincs", "nincs 'nincs'"), ("player.items.5", "index"),
                               ("player.items.nincs_ilyen", "kulcsú elem"),
                               ("vip.points.tovabb", "nem bontható"),
                               ("player.items[1", "lezáratlan")):
            with self.assertRaises(ValueError) as ctx:
                self.save.resolve_node(path)
            self.assertIn(fragment, str(ctx.exception), path)

    def test_full_depth_tree_has_no_collapsed_nodes(self):
        lines = self.save.dump_path("player", max_depth=None)
        text = "\n".join(lines)
        self.assertNotIn("…", text)
        self.assertIn("[0] crystal_jar:", text)
        self.assertIn("accessory_crystal_jar_ability_1: 10", text)
        # behúzás: a tárgy mezői mélyebben állnak, mint a tömbelem sora
        depth = {ln.strip().split(":")[0]: len(ln) - len(ln.lstrip()) for ln in lines}
        self.assertLess(depth["[0] crystal_jar"], depth["copies"])

    def test_limited_depth_collapses_and_whole_save_is_reachable(self):
        self.assertEqual(self.save.dump_path("player", max_depth=1),
                         ["items: array(2) [crystal_jar, gem_ring]"])
        lines = self.save.dump_path("player", max_depth=2)
        self.assertEqual(lines[0], "items:")
        self.assertEqual(lines[1], "  [0] crystal_jar: map(9) …")
        whole = "\n".join(self.save.dump_path("", max_depth=None))
        for section in ("player:", "vip:", "currency:", "events:", "user:"):
            self.assertIn(section, whole)

    def test_colour_only_when_asked(self):
        plain = self.save.dump_path("vip", color=False)
        self.assertFalse(any("\033[" in ln for ln in plain))
        painted = self.save.dump_path("vip", color=True)
        self.assertIn("\033[1;36mpoints\033[0m: \033[33m3350\033[0m", painted)
        self.assertEqual([re.sub(r"\033\[[0-9;]*m", "", ln) for ln in painted], plain)


class TreePathSetFieldTests(unittest.TestCase):
    """375: a --set-field a fa-nézet bármely szám-útvonalára ír (az app súgója ezt adja).
    Élő út (resolve_value -> patch_value -> finish_save), típus- és mellékhatás-ellenőrzéssel."""

    def setUp(self):
        self.buf = build_save(1742030218, 5, 1, 10)

    def edit(self, path, spec):
        save = bse.Save(self.buf)
        value, vs, ve, _ = save.find_field_path(path)
        new_value = bse.resolve_value(value, spec)
        out, _ = bse.finish_save(bse.patch_value(self.buf, vs, ve, new_value))
        final = bse.Save(out)
        self.assertTrue(final.is_valid(), path)
        return final, new_value

    def test_item_key_index_and_bracket_paths_hit_the_same_field(self):
        for path in ("player.items.gem_ring.copies", "player.items.1.copies",
                     "player.items[1].copies"):
            final, new_value = self.edit(path, "+3")
            self.assertIsInstance(new_value, int)
            self.assertEqual(final.find_item_int("gem_ring", "copies")[0], 4, path)
            self.assertEqual(final.find_item_int("crystal_jar", "copies")[0], 5, path)
            self.assertEqual(final.find_jar_counter()[0], 10, path)

    def test_nested_counter_and_dotted_key(self):
        final, _ = self.edit(
            "player.items.crystal_jar.ability_counters.accessory_crystal_jar_ability_1", "+5")
        self.assertEqual(final.find_jar_counter()[0], 15)
        final, _ = self.edit("events.soul.common", "350")         # kódolásváltás fixnum→uint16
        self.assertEqual(final.resolve_node("events.soul.common"), 350)
        self.assertEqual(final.resolve_node("events.currencies.red"), 5)

    def test_float_field_keeps_float_and_other_fields(self):
        final, new_value = self.edit("player.items.gem_ring.accessory_experience", "+0.5")
        self.assertIsInstance(new_value, float)
        self.assertEqual(final.resolve_node("player.items.gem_ring.accessory_experience"), 7500.5)
        self.assertEqual(final.resolve_node("player.items.crystal_jar.accessory_experience"), 7500.0)

    def test_non_numeric_targets_are_rejected_before_writing(self):
        save = bse.Save(self.buf)
        for path in ("player.items.gem_ring.key", "player.items.gem_ring.evolved",
                     "player.items.gem_ring", "player.items", "vip"):
            with self.assertRaises(ValueError, msg=path):
                save.find_field_path(path)


class BatchEditTests(unittest.TestCase):
    """377: több mező egy írással; bármely hiba = semmi nem módosul."""

    def setUp(self):
        self.buf = build_save(1742030218, 5, 1, 10)

    def test_parse_both_line_forms_comments_and_quotes(self):
        text = """# megjegyzés
        events.soul.common  0
        make -C '/x y/Butcher hero' save-field FIELD=player.items.gem_ring.copies COUNT=+2  # app
        make save-field FIELD='currency.geode' COUNT=-5
        """
        self.assertEqual(bse.parse_batch(text), [("events.soul.common", "0"),
                                                 ("player.items.gem_ring.copies", "+2"),
                                                 ("currency.geode", "-5")])

    def test_parse_rejects_bad_lines_duplicates_and_empty(self):
        for text in ("vip.points", "vip.points sok", "vip.points 1 2", "FIELD=vip.points",
                     "vip.points 1\nvip.points 2", "# csak megjegyzés\n"):
            with self.assertRaises(ValueError, msg=text):
                bse.parse_batch(text)

    def test_one_write_applies_all_including_encoding_change(self):
        edits = [("events.soul.common", "350"),          # fixnum → uint16: eltolja a továbbiakat
                 ("player.items.gem_ring.copies", "+2"),
                 ("player.items.crystal_jar.ability_counters.accessory_crystal_jar_ability_1", "0"),
                 ("user.in_apps_bought_value_in_rewarded", "+0.5")]
        out, _, rows = bse.apply_field_edits(self.buf, edits)
        final = bse.Save(out)
        self.assertTrue(final.is_valid())
        self.assertEqual(rows[0], ("events.soul.common", 7, 350))
        self.assertEqual(final.find_item_int("gem_ring", "copies")[0], 3)
        self.assertEqual(final.find_jar_counter()[0], 0)
        got = final.find_field_path("user.in_apps_bought_value_in_rewarded")[0]
        self.assertIsInstance(got, float)
        self.assertEqual(got, 3350.5)
        # érintetlen mezők
        self.assertEqual(final.find_item_int("crystal_jar", "copies")[0], 5)
        self.assertEqual(final.resolve_node("events.currencies.red"), 5)
        self.assertEqual(final.find_field_path("vip.points")[0], 3350)

    def test_any_bad_edit_raises_before_output(self):
        for bad in (("vip.nincs", "0"), ("player.items.gem_ring.key", "0"),
                    ("player.items.gem_ring.copies", "+0.5")):
            with self.assertRaises(ValueError, msg=bad):
                bse.apply_field_edits(self.buf, [("events.soul.common", "0"), bad])

    def test_missing_fields_are_skipped_and_left_alone(self):
        """378: a mentésben nem létező mező (kulcs, szülő, tárgykulcs, index) a csomagban
        átugorható; a többi mező íródik, más hiba továbbra is megállít."""
        missing = [("events.nincs_ilyen", "0"), ("nincs_szekcio.mezo", "0"),
                   ("player.items.nincs_targy.copies", "0"), ("player.items.99.copies", "0")]
        skipped = []
        out, _, rows = bse.apply_field_edits(
            self.buf, [("events.soul.common", "0")] + missing, skipped)
        self.assertEqual([p for p, _ in skipped], [p for p, _ in missing])
        self.assertEqual(rows, [("events.soul.common", 7, 0)])
        final = bse.Save(out)
        self.assertTrue(final.is_valid())
        self.assertEqual(final.resolve_node("events.soul.common"), 0)
        self.assertEqual(final.find_item_int("gem_ring", "copies")[0], 1)
        # skipped lista nélkül a hiányzó mező továbbra is hiba (save-field viselkedése)
        with self.assertRaises(bse.MissingPath):
            bse.apply_field_edits(self.buf, missing[:1])
        # nem hiányzó, hanem hibás cél (nem szám, rossz típus) a csomagban is megállít
        for bad in (("player.items.gem_ring.key", "0"), ("player.items.gem_ring.copies", "+0.5")):
            with self.assertRaises(ValueError, msg=bad):
                bse.apply_field_edits(self.buf, [bad], [])


if __name__ == "__main__":
    unittest.main()
