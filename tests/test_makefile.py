"""Offline Makefile checks (make -n only): no capture, input or save writes."""
from pathlib import Path
import subprocess
import unittest

REPO = Path(__file__).resolve().parents[1]


def dry(*args, check=True):
    run = subprocess.run(["make", "-n", *args], cwd=REPO, capture_output=True, text=True)
    if check:
        run.check_returncode()
    return run


class MakefileTests(unittest.TestCase):
    def test_plain_make_only_prints_help(self):
        # 373: a sima `make` a súgót mutatja; semmit nem futtat a printf/awk súgón kívül.
        preview = dry().stdout
        self.assertEqual(preview, dry("help").stdout)
        for needle in ("butcher-save-edit.py", "install-git-hooks.sh", "build-app.sh"):
            self.assertNotIn(needle, preview)
        for line in preview.splitlines():
            self.assertRegex(line, r"^(printf|awk) ")

    def test_legacy_collector_targets_are_gone(self):
        # 375: a gyűjtő kizárólag a Butcher Hero Autoplayer app; nincs régi indító.
        for target in ("start", "stop", "status", "install-cli"):
            run = dry(target, check=False)
            self.assertNotEqual(run.returncode, 0, target)
        self.assertEqual(dry("app").stdout.split(), ["./scripts/build-app.sh"])
        for removed in ("scripts/butcher-hero.py", "scripts/supervise-free-rewards.py",
                        "scripts/start-free-rewards.sh", "dashboard"):
            self.assertFalse((REPO / removed).exists(), removed)

    def test_save_writers_require_explicit_count(self):
        # 373: írási célok nem írhatnak egy alapértelmezett +1-et.
        for target, extra in (("save-copies", []), ("save-jar", []),
                              ("save-field", ["FIELD=crystals.geodes_opened_count"])):
            run = dry(target, *extra, check=False)
            self.assertNotEqual(run.returncode, 0, target)
            self.assertIn("COUNT", run.stderr)
            self.assertNotIn("butcher-save-edit.py", run.stdout)
        self.assertEqual(dry("save-copies", "COUNT=+1").stdout.split(),
                         ["python3", "scripts/butcher-save-edit.py", "--item", "crystal_jar",
                          "--copies", "+1"])

    def test_paths_reach_the_script_quoted(self):
        # 374/375: a fa-útvonal shell-jelei ([ ], |) nem értelmeződnek a receptben.
        tree = dry("save-tree", "SECTION=player.items[0]", "COLOR=1").stdout
        self.assertIn("--tree 'player.items[0]'", tree)
        self.assertIn("--color", tree)
        self.assertIn("--tree ''", dry("save-tree").stdout)
        field = "player.items.crystal_jar.ability_counters.x|first_proc_attempts"
        self.assertIn(f"--set-field '{field}' '+1'",
                      dry("save-field", f"FIELD={field}", "COUNT=+1").stdout)

    def test_save_batch_defaults_and_dry_run(self):
        # 377: csomag egy írással; DRY=1 csak próba.
        self.assertEqual(dry("save-batch").stdout.split(),
                         ["python3", "scripts/butcher-save-edit.py", "--batch",
                          "'save-batches/napi-procok.txt'"])
        self.assertIn("--dry-run", dry("save-batch", "BATCH=masik", "DRY=1").stdout)
        self.assertIn("'save-batches/masik.txt'", dry("save-batch", "BATCH=masik").stdout)
        self.assertTrue((REPO / "save-batches/napi-procok.txt").exists())


if __name__ == "__main__":
    unittest.main()
