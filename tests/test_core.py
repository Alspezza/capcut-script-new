import json
import tempfile
import unittest
from pathlib import Path

from capcut_tool import core, matching
from capcut_tool.project import DraftProject, latest_backup, scan_project_dir

AUDIO_RULES = [
    {
        "id": "r1",
        "sound": "lib_snapshot_px_camera-flash-2-494028_1_45.wav",
        "action": "set",
        "db": -10.0,
        "enabled": True,
    },
    {
        "id": "r2",
        "sound": "px_descent-whoosh-long-cinematic-sound-effect-405921.wav",
        "action": "set",
        "db": -17.5,
        "enabled": True,
    },
    {
        "id": "r3",
        "sound": "px_ui-click-43196.wav",
        "action": "delete",
        "db": None,
        "enabled": True,
    },
]
SCALE_RULES = [
    {
        "id": "s1",
        "name": "HUD",
        "type": "regex",
        "pattern": r"(?:^|[^a-z0-9])(?:hud|hub)[ _\-]?\d+",
        "percent": 125.0,
        "enabled": True,
    }
]


def sample_draft():
    return {
        "id": "draft",
        "tracks": [
            {
                "type": "video",
                "segments": [
                    {
                        "id": "v1",
                        "material_id": "vm1",
                        "target_timerange": {"start": 0, "duration": 1000},
                        "clip": {"scale": {"x": 1.0, "y": 1.0}, "transform": {"x": 0.0, "y": 0.0}},
                    },
                    {
                        "id": "v2",
                        "material_id": "vm2",
                        "target_timerange": {"start": 1000, "duration": 1000},
                        "clip": {"scale": {"x": 1.07, "y": 1.07}},
                    },
                ],
            },
            {
                "type": "audio",
                "segments": [
                    {
                        "id": "a1",
                        "material_id": "am1",
                        "volume": 1.0,
                        "target_timerange": {"start": 0, "duration": 100},
                    },
                    {
                        "id": "a2",
                        "material_id": "am2",
                        "volume": 1.0,
                        "target_timerange": {"start": 100, "duration": 100},
                    },
                    {
                        "id": "a3",
                        "material_id": "am3",
                        "volume": 0.9,
                        "target_timerange": {"start": 300, "duration": 100},
                    },
                ],
            },
        ],
        "materials": {
            "videos": [
                {"id": "vm1", "material_name": "hud_3_0.mp4"},
                {"id": "vm2", "material_name": "1.mp4"},
            ],
            "audios": [
                {"id": "am1", "name": "lib_snapshot_px_camera-flash-2-494028_1_45.wav"},
                {"id": "am2", "name": "px_descent-whoosh-long-cinematic-sound-effect-405921.wav"},
                {"id": "am3", "name": "px_ui-click-43196.wav"},
            ],
        },
    }


class MatchingTest(unittest.TestCase):
    def test_normalize_strips_trim_suffix(self):
        self.assertEqual(
            matching.normalize_sound(
                "lib_type_px_oldfashioned-typewriter-20367_0_87.wav"
            ),
            matching.normalize_sound(
                "lib_type_px_oldfashioned-typewriter-20367_0_60.wav"
            ),
        )

    def test_variants_match_rule(self):
        key = matching.normalize_sound(
            "lib_type_px_keyboard-typing-sound-effect-335503_0_60.wav"
        )
        for variant in (
            "lib_type_px_keyboard-typing-sound-effect-335503_0_114.wav",
            "lib_type_px_keyboard-typing-sound-effect-335503_0_133.wav",
        ):
            self.assertTrue(matching.sound_matches(variant, key))

    def test_unrelated_sound_does_not_match(self):
        key = matching.normalize_sound("px_simple-whoosh-03-433005.wav")
        self.assertFalse(matching.sound_matches("px_simple-whoosh-02-433006.wav", key))

    def test_hud_regex(self):
        matcher = matching.make_scale_matcher(SCALE_RULES[0])
        self.assertTrue(matcher("hud_3_0.mp4"))
        self.assertTrue(matcher("hub_14_0.mp4"))
        self.assertTrue(matcher("hud-36-0.mp4"))
        self.assertFalse(matcher("1.mp4"))
        self.assertFalse(matcher("hudson.mp4"))


class DbTest(unittest.TestCase):
    def test_minus_one_db(self):
        self.assertAlmostEqual(core.db_to_volume(-1.0), 0.891251, places=5)

    def test_roundtrip(self):
        for db in (-24.0, -17.5, -4.0, 0.0, 6.0):
            self.assertAlmostEqual(core.volume_to_db(core.db_to_volume(db)), db, places=6)


class ProjectFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "draft_info.json"
        self.path.write_text(
            json.dumps(sample_draft(), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_scan(self):
        infos = scan_project_dir(Path(self.tmp.name))
        self.assertEqual(len(infos), 1)
        self.assertEqual(infos[0].video_segments, 2)
        self.assertEqual(infos[0].audio_segments, 3)

    def test_analyze_plan(self):
        project = DraftProject.load(self.path)
        plan = core.analyze(project, AUDIO_RULES, SCALE_RULES)
        self.assertEqual(plan.count("volume"), 2)  # camera flash + descent
        self.assertEqual(plan.count("delete"), 1)
        self.assertEqual(plan.count("scale"), 1)
        self.assertEqual(plan.total, 4)
        self.assertEqual(plan.matches_for("r1"), 1)
        self.assertEqual(plan.matches_for("s1"), 1)

    def test_apply_and_backup(self):
        project = DraftProject.load(self.path)
        plan = core.analyze(project, AUDIO_RULES, SCALE_RULES)
        result = core.apply_plan(project, plan, create_backup=True)
        self.assertEqual(result.changes_applied, 3)
        self.assertEqual(result.clips_deleted, 1)
        self.assertIsNotNone(result.backup)
        self.assertTrue(Path(result.backup).is_file())

        data = json.loads(self.path.read_text(encoding="utf-8"))
        video = data["tracks"][0]["segments"]
        self.assertAlmostEqual(video[0]["clip"]["scale"]["x"], 1.25)
        self.assertAlmostEqual(video[0]["clip"]["scale"]["y"], 1.25)
        self.assertAlmostEqual(video[1]["clip"]["scale"]["x"], 1.07)

        audio = data["tracks"][1]["segments"]
        self.assertEqual([s["id"] for s in audio], ["a1", "a2"])
        self.assertAlmostEqual(audio[0]["volume"], core.db_to_volume(-10.0), places=5)
        self.assertAlmostEqual(audio[1]["volume"], core.db_to_volume(-17.5), places=5)

        # Повторный анализ не должен находить изменений.
        project2 = DraftProject.load(self.path)
        plan2 = core.analyze(project2, AUDIO_RULES, SCALE_RULES)
        self.assertEqual(plan2.total, 0)

    def test_compact_style_preserved(self):
        project = DraftProject.load(self.path)
        self.assertEqual(project.style, "compact")
        project.save(create_backup=False)
        text = self.path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith('{"id":"draft"'))

    def test_spaced_style_preserved(self):
        spaced = json.dumps(sample_draft(), ensure_ascii=False, indent=None)
        self.path.write_text(spaced, encoding="utf-8")
        project = DraftProject.load(self.path)
        self.assertEqual(project.style, "spaced")
        project.save(create_backup=False)
        self.assertTrue(self.path.read_text(encoding="utf-8").startswith('{"id": "draft"'))


class LockAndBackupTest(unittest.TestCase):
    def test_backup_appears_in_latest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft_info.json"
            path.write_text(json.dumps(sample_draft()), encoding="utf-8")
            project = DraftProject.load(path)
            backup = project.make_backup()
            self.assertEqual(latest_backup(path), backup)


class PresetTest(unittest.TestCase):
    def test_conflicting_pdf_values_use_page_1_2(self):
        from capcut_tool.preset import DEFAULT_AUDIO_RULES

        values = {rule["sound"]: rule.get("db") for rule in DEFAULT_AUDIO_RULES}
        self.assertEqual(
            values["px_descent-whoosh-long-cinematic-sound-effect-405921.wav"], -20.0
        )
        self.assertEqual(values["px_whoosh-bright-panning-6-620360.wav"], -22.0)

    def test_exported_preset_matches_defaults(self):
        from capcut_tool.preset import default_preset

        path = Path(__file__).resolve().parent.parent / "presets" / "78_pdf_preset.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["audio_rules"]), len(default_preset()["audio_rules"]))
        self.assertEqual(data["scale_rules"][0]["percent"], 125.0)


if __name__ == "__main__":
    unittest.main()
