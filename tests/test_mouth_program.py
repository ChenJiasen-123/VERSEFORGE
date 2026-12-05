import copy
import math
import unittest

from performance.mouth_program import (
    AUTHORING_SCHEMA,
    BILABIALS,
    CALIBRATED_CHANNELS,
    CLOSURE_SECONDS,
    DEFAULT_CHANNELS,
    FINALS,
    MAX_CLOSURE_FRACTION,
    MOUTH_CHANNELS,
    PRESERVED_CHANNELS,
    SCHEMA,
    build_mouth_input,
    compile_mouth_program,
    final_from_syllable,
    initial_from_syllable,
    overlay_mouth_frames,
    pinyin_for_char,
    validate_mouth_program,
)

POEM_LINES = ["春眠不觉晓，", "处处闻啼鸟。"]
POEM_ANCHORS = {"line.1.start": 1.0, "line.2.start": 3.0, "poem.end": 5.0}
POEM_TEXT = "春眠不觉晓处处闻啼鸟"


def frames(count, positions=None, fps=30.0):
    base = list(positions) if positions is not None else [0.5] * 32
    return [{"t": i / fps, "positions": list(base)} for i in range(count)]


class ConstantsTests(unittest.TestCase):
    def test_public_contract(self):
        self.assertEqual(SCHEMA, "vf-mouth-program-1")
        self.assertEqual(AUTHORING_SCHEMA, "vf-mouth-authoring-1")
        self.assertEqual(MOUTH_CHANNELS, tuple(range(12, 26)))
        self.assertEqual(PRESERVED_CHANNELS, (20, 22))
        self.assertEqual(DEFAULT_CHANNELS, (12, 15, 17, 18, 21, 23, 24, 25))
        self.assertEqual(CALIBRATED_CHANNELS,
                         (12, 13, 14, 15, 16, 17, 18, 19, 21, 23, 24, 25))
        for channels in (DEFAULT_CHANNELS, CALIBRATED_CHANNELS):
            self.assertTrue(set(channels) <= set(MOUTH_CHANNELS))
            self.assertFalse(set(channels) & set(PRESERVED_CHANNELS))
        self.assertEqual(len(FINALS), 37)


class FinalFromSyllableTests(unittest.TestCase):
    CASES = {
        # plain finals
        "chun1": "un", "chun": "un", "zhong1": "ong", "xing4": "ing",
        "hao3": "ao", "ni3": "i", "lun2": "un", "lu4": "u", "nu2": "u",
        # y / w spellings
        "yi1": "i", "ya2": "ia", "ye4": "ie", "yao3": "iao", "you3": "iu",
        "yan2": "ian", "yin1": "in", "yang2": "iang", "ying1": "ing",
        "yong3": "iong", "yu2": "v", "yue4": "ue", "yuan2": "van", "yun2": "vn",
        "wu3": "u", "wa1": "ua", "wo3": "uo", "wai4": "uai", "wei4": "ui",
        "wan2": "uan", "wen2": "un", "wang2": "uang", "weng1": "ueng",
        # j/q/x + u is ü
        "ju4": "v", "jue2": "ue", "juan3": "van", "jun1": "vn",
        "qu4": "v", "que4": "ue", "quan2": "van", "qun2": "vn",
        "xu1": "v", "xue2": "ue", "xuan1": "van", "xun2": "vn",
        # lü / nü spellings
        "lv4": "v", "lu:4": "v", "nü3": "v", "lüe4": "ue", "nüe4": "ue",
        "lve4": "ue", "nve4": "ue",
        # apical vowel has no filmed shape: marked approximation
        "zhi1": "e", "chi2": "e", "shi4": "e", "ri4": "e",
        "zi3": "e", "ci2": "e", "si1": "e",
        # erhua and er itself
        "huar1": "ua", "wanr4": "uan", "er2": "er", "er": "er",
        # tone marks and capitals
        "zhōng": "ong", "chūn": "un", "huā": "ua", "nǚ": "v", "lǜ": "v",
        "xué": "ue", "xiǎo": "iao", "Chun1": "un", "jü4": "v",
        # already normalized finals
        "ong": "ong", "ou": "ou", "eh": "eh", "a": "a",
    }

    def test_supported_finals_table(self):
        self.assertEqual(len(FINALS), 37)

    def test_cases(self):
        self.assertGreaterEqual(len(self.CASES), 20)
        for syllable, expected in self.CASES.items():
            with self.subTest(syllable=syllable):
                self.assertEqual(final_from_syllable(syllable), expected)
                self.assertIn(final_from_syllable(syllable), FINALS)

    def test_unknown_and_empty(self):
        self.assertEqual(final_from_syllable("xyz"), "e")
        self.assertEqual(final_from_syllable("n"), "e")
        with self.assertRaises(ValueError):
            final_from_syllable("")
        with self.assertRaises(ValueError):
            final_from_syllable(None)


class PinyinForCharTests(unittest.TestCase):
    def test_dictionary_and_polyphones(self):
        self.assertEqual(pinyin_for_char("中"), "zhong")
        self.assertEqual(pinyin_for_char("行"), "xing")
        self.assertEqual(pinyin_for_char("女"), "nv")
        self.assertEqual(pinyin_for_char("绿"), "lv")
        self.assertEqual(pinyin_for_char("春"), "chun")
        self.assertEqual(pinyin_for_char("眠"), "mian")
        self.assertNotIn(":", pinyin_for_char("绿"))

    def test_caller_override(self):
        self.assertEqual(pinyin_for_char("行", polyphones={"行": "hang2"}), "hang")
        self.assertEqual(pinyin_for_char("绿", polyphones={"绿": "lu:4"}), "lv")

    def test_fallbacks(self):
        self.assertIsNone(pinyin_for_char("A"))  # only a capitalised reading exists
        self.assertIsNone(pinyin_for_char("😀"))
        with self.assertRaises(ValueError):
            pinyin_for_char("春天")


class BuildMouthInputTests(unittest.TestCase):
    def test_even_split_without_text(self):
        result = build_mouth_input(POEM_LINES, POEM_ANCHORS, None, 5.0)
        self.assertEqual(result["schema"], AUTHORING_SCHEMA)
        self.assertFalse(result["calibrated_lips"])
        self.assertEqual(result["intensity"], 1.0)
        clips = result["clips"]
        self.assertEqual(len(clips), 10)
        self.assertEqual("".join(c["char"] for c in clips), POEM_TEXT)
        self.assertEqual(clips[0]["id"], "L1C1")
        self.assertEqual(clips[5]["id"], "L2C1")
        self.assertEqual((clips[0]["line_index"], clips[0]["char_index"]), (0, 0))
        self.assertEqual((clips[5]["line_index"], clips[5]["char_index"]), (1, 0))
        self.assertAlmostEqual(clips[0]["start_s"], 1.0)
        self.assertAlmostEqual(clips[0]["end_s"], 1.4)
        self.assertAlmostEqual(clips[-1]["end_s"], 5.0)
        for clip in clips:
            self.assertTrue(clip["char"].isalnum())
            self.assertGreater(clip["end_s"], clip["start_s"])
            self.assertGreaterEqual(clip["start_s"], 0.0)
            self.assertLessEqual(clip["end_s"], 5.0)
            self.assertIn(clip["final"], FINALS)
        for earlier, later in zip(clips, clips[1:]):
            self.assertLessEqual(earlier["end_s"], later["start_s"])

    def test_punctuation_is_skipped(self):
        result = build_mouth_input(
            ["春眠不觉晓，", "处处闻啼鸟。"], POEM_ANCHORS, None, 5.0)
        self.assertEqual(len(result["clips"]), 10)
        self.assertFalse(any(c["char"] in "，。！？、" for c in result["clips"]))

    def test_line_ends_take_priority(self):
        result = build_mouth_input(
            POEM_LINES, POEM_ANCHORS, None, 5.0, line_ends=[1.5, 4.0])
        clips = result["clips"]
        self.assertAlmostEqual(clips[4]["end_s"], 1.5)
        self.assertAlmostEqual(clips[5]["start_s"], 3.0)
        self.assertAlmostEqual(clips[9]["end_s"], 4.0)
        # line 1 now spans 1.0-1.5, so every character lasts 0.1 s
        self.assertAlmostEqual(clips[1]["end_s"] - clips[1]["start_s"], 0.1)

    def test_line_end_falls_back_to_duration(self):
        anchors = {"line.1.start": 0.5}
        result = build_mouth_input(["春"], anchors, None, 4.0)
        self.assertAlmostEqual(result["clips"][0]["end_s"], 4.0)

    def test_blank_lines_are_skipped(self):
        result = build_mouth_input(
            ["春眠", "", "不觉"], {"line.1.start": 0.5, "line.2.start": 2.0}, None, 4.0)
        clips = result["clips"]
        self.assertEqual([c["char"] for c in clips], list("春眠不觉"))
        self.assertEqual([c["line_index"] for c in clips], [0, 0, 1, 1])
        self.assertEqual(clips[2]["id"], "L2C1")

    def test_explicit_text_wins(self):
        chars = []
        for index, char in enumerate(POEM_TEXT):
            start = 0.5 + index * 0.2
            chars.append({"char": char, "start_s": start, "end_s": start + 0.15})
        result = build_mouth_input(
            POEM_LINES, POEM_ANCHORS, {"confidence": "character", "chars": chars}, 5.0)
        clips = result["clips"]
        self.assertAlmostEqual(clips[0]["start_s"], 0.5)
        self.assertAlmostEqual(clips[0]["end_s"], 0.65)
        self.assertAlmostEqual(clips[7]["start_s"], 1.9)
        self.assertAlmostEqual(clips[-1]["end_s"], 2.45)

    def test_text_is_clamped_to_duration(self):
        chars = [{"char": char, "start_s": 4.9, "end_s": 9.0} for char in POEM_TEXT]
        result = build_mouth_input(
            POEM_LINES, POEM_ANCHORS, {"chars": chars}, 5.0)
        self.assertLessEqual(max(c["end_s"] for c in result["clips"]), 5.0)

    def test_text_mismatch_is_rejected(self):
        text = {"chars": [{"char": "春", "start_s": 0.0, "end_s": 0.5}]}
        with self.assertRaises(ValueError):
            build_mouth_input(POEM_LINES, POEM_ANCHORS, text, 5.0)
        wrong = [{"char": "秋", "start_s": 0.0, "end_s": 0.1} for _ in POEM_TEXT]
        with self.assertRaises(ValueError):
            build_mouth_input(POEM_LINES, POEM_ANCHORS, {"chars": wrong}, 5.0)

    def test_out_of_bounds_anchors_are_rejected(self):
        with self.assertRaises(ValueError):
            build_mouth_input(POEM_LINES, {"line.1.start": 6.0}, None, 5.0)
        with self.assertRaises(ValueError):
            build_mouth_input(
                POEM_LINES, POEM_ANCHORS, None, 5.0, line_ends=[9.0, None])
        with self.assertRaises(ValueError):
            build_mouth_input(POEM_LINES, {}, None, 5.0)
        with self.assertRaises(ValueError):
            build_mouth_input(POEM_LINES, POEM_ANCHORS, None, 0.0)
        with self.assertRaises(ValueError):
            build_mouth_input(POEM_LINES, POEM_ANCHORS, None, 5.0, intensity=1.5)

    def test_confidence_labels(self):
        result = build_mouth_input(
            ["春行是绿"], {"line.1.start": 0.0}, None, 2.0)
        confidence = {c["char"]: c["pinyin_confidence"] for c in result["clips"]}
        self.assertEqual(confidence["春"], "cedict")
        self.assertEqual(confidence["行"], "polyphone")
        self.assertEqual(confidence["绿"], "polyphone")
        self.assertEqual(confidence["是"], "fallback")  # apical shi -> e


class CompileAndValidateTests(unittest.TestCase):
    def build(self, **kwargs):
        return build_mouth_input(POEM_LINES, POEM_ANCHORS, None, 5.0, **kwargs)

    def test_compiles_and_validates(self):
        program = compile_mouth_program(self.build(), 5.0)
        self.assertEqual(program["schema_version"], SCHEMA)
        self.assertEqual(program["source"], "oralmotion")
        self.assertEqual(program["fps"], 30.0)
        self.assertEqual(program["duration_s"], 5.0)
        self.assertEqual(program["channels"], list(DEFAULT_CHANNELS))
        validate_mouth_program(program, 5.0)
        validate_mouth_program(program, 5.0, 30.0)
        events = program["events"]
        self.assertEqual(len(events), 10)
        self.assertEqual(events[0]["char"], "春")
        self.assertEqual(events[0]["final"], "un")
        self.assertAlmostEqual(events[0]["t"], 1.0)
        self.assertAlmostEqual(events[0]["duration_s"], 0.4)
        for earlier, later in zip(events, events[1:]):
            self.assertLess(earlier["t"], later["t"])
            self.assertLessEqual(earlier["t"] + earlier["duration_s"], later["t"] + 1e-9)
        for event in events:
            self.assertTrue(0 <= event["open"] <= 1)
            self.assertTrue(0 <= event["round"] <= 1)
            self.assertTrue(0 <= event["spread"] <= 1)
            self.assertIn(event["final"], FINALS)
        self.assertAlmostEqual(events[0]["open"], 0.41)  # un: u then e_near/n_end

    def test_peak_values_follow_the_final(self):
        program = compile_mouth_program(self.build(), 5.0)
        finals = {event["char"]: event for event in program["events"]}
        self.assertAlmostEqual(finals["春"]["round"], 0.76)  # un holds u
        self.assertAlmostEqual(finals["春"]["open"], 0.41)   # ...then e_near
        self.assertAlmostEqual(finals["晓"]["spread"], 0.55)  # iao starts at i

    def test_validate_rejects_tampering(self):
        program = compile_mouth_program(self.build(), 5.0)
        cases = {}
        overlap = copy.deepcopy(program)
        overlap["events"][1]["t"] = overlap["events"][0]["t"]
        cases["overlap"] = overlap
        unordered = copy.deepcopy(program)
        unordered["events"][0]["t"], unordered["events"][1]["t"] = (
            unordered["events"][1]["t"], unordered["events"][0]["t"])
        cases["unordered"] = unordered
        beyond = copy.deepcopy(program)
        beyond["events"][-1]["duration_s"] += 1.0
        cases["beyond"] = beyond
        negative = copy.deepcopy(program)
        negative["events"][0]["t"] = -0.5
        cases["negative"] = negative
        preserved = copy.deepcopy(program)
        preserved["channels"] = list(preserved["channels"]) + [20]
        cases["smile_axis"] = preserved
        preserved_22 = copy.deepcopy(program)
        preserved_22["channels"] = list(preserved_22["channels"]) + [22]
        cases["smile_axis_22"] = preserved_22
        outside = copy.deepcopy(program)
        outside["channels"] = list(outside["channels"]) + [26]
        cases["outside_mouth"] = outside
        bad_schema = copy.deepcopy(program)
        bad_schema["schema_version"] = "vf-mouth-program-2"
        cases["schema"] = bad_schema
        for name, data in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(ValueError):
                    validate_mouth_program(data, 5.0)
        with self.assertRaises(ValueError):
            validate_mouth_program(program, 6.0)
        with self.assertRaises(ValueError):
            validate_mouth_program(program, 5.0, 25.0)
        with self.assertRaises(ValueError):
            validate_mouth_program([], 5.0)

    def test_compile_rejects_overlapping_clips(self):
        built = self.build()
        built["clips"][1]["start_s"] = built["clips"][0]["start_s"]
        with self.assertRaises(ValueError):
            compile_mouth_program(built, 5.0)
        built = self.build()
        built["clips"][0]["end_s"] = 99.0
        with self.assertRaises(ValueError):
            compile_mouth_program(built, 5.0)
        with self.assertRaises(ValueError):
            compile_mouth_program({"schema": "nope", "clips": []}, 5.0)

    def test_recompiles_identically(self):
        first = compile_mouth_program(self.build(), 5.0)
        second = compile_mouth_program(self.build(), 5.0)
        self.assertEqual(first, second)

    def test_calibrated_lips_channels(self):
        program = compile_mouth_program(self.build(calibrated_lips=True), 5.0)
        self.assertEqual(program["channels"], list(CALIBRATED_CHANNELS))
        for index in (13, 14, 16, 19):
            self.assertIn(index, program["channels"])
        validate_mouth_program(program, 5.0)
        for index in (13, 14, 16, 19):
            self.assertNotIn(index, DEFAULT_CHANNELS)


class BilabialClosureTests(unittest.TestCase):

    def program(self, pinyin, span=1.0):
        authoring = build_mouth_input(
            ["字"], {"line.1.start": .5}, None, 2.0,
            line_ends=[.5 + span], polyphones={"字": pinyin})
        authoring.pop("bilabial_closure_mode")
        return authoring, compile_mouth_program(authoring, 2.0)

    def test_b_p_m_close_then_resume_final_without_changing_time(self):
        for pinyin in ("ba1", "pao3", "ma1", "ming2", "Bǐ", "pú", "mèi"):
            with self.subTest(pinyin=pinyin):
                authoring, program = self.program(pinyin)
                event = program["events"][0]
                self.assertEqual(event["t"], .5)
                self.assertEqual(event["duration_s"], 1.0)
                self.assertEqual(event["initial"], pinyin[0].lower())
                self.assertGreater(event["closure_s"], 0)
                self.assertLessEqual(event["closure_s"], .08)
                rows = frames(61)
                overlay_mouth_frames(rows, program)
                self.assertEqual(rows[15]["positions"][24:26], [0.0, 0.0])
                self.assertEqual(rows[16]["positions"][24:26], [0.0, 0.0])
                self.assertGreater(max(r["positions"][24] for r in rows[18:43]), 0.0)
                self.assertEqual(rows[45]["positions"], [.5] * 32)
                for index, row in enumerate(rows):
                    for channel in (*range(12), *PRESERVED_CHANNELS, *range(26, 32)):
                        self.assertEqual(row["positions"][channel], .5)
                    if index < 15 or index > 45:
                        self.assertEqual(row["positions"], [.5] * 32)
                validate_mouth_program(program, 2.0)

    def test_non_bilabials_keep_identical_trajectories(self):
        for pinyin in ("fa1", "na1", "la1", "wang2", "a1", "zhong1"):
            authoring, new = self.program(pinyin)
            authoring.pop("bilabial_closure")
            legacy = compile_mouth_program(authoring, 2.0)
            self.assertEqual(new["events"], legacy["events"])
            a, b = frames(61), frames(61)
            overlay_mouth_frames(a, new)
            overlay_mouth_frames(b, legacy)
            self.assertEqual(a, b)

    def test_historical_authoring_preserves_old_bilabial_behavior(self):
        authoring, new = self.program("ba1")
        authoring.pop("bilabial_closure")
        old = compile_mouth_program(authoring, 2.0)
        self.assertNotIn("bilabial_closure", old)
        self.assertNotIn("closure_s", old["events"][0])
        validate_mouth_program(old, 2.0)

    def test_short_syllable_gets_closed_sample_without_extending_window(self):
        _, program = self.program("pu1", span=.06)
        event = program["events"][0]
        self.assertLess(event["closure_s"], event["duration_s"])
        rows = frames(61)
        overlay_mouth_frames(rows, program)
        self.assertEqual(rows[15]["positions"][24:26], [0.0, 0.0])
        self.assertEqual(rows[17]["positions"], [.5] * 32)

    def test_invalid_or_forged_closure_rejected(self):
        _, program = self.program("ma1")
        for edit in ({"closure_s": 2.0}, {"initial": "f"}, {"closure_s": float('nan')}):
            bad = copy.deepcopy(program)
            bad["events"][0].update(edit)
            with self.assertRaises(ValueError):
                validate_mouth_program(bad, 2.0)


class OverlayMouthFramesTests(unittest.TestCase):
    PRESERVED = tuple(range(0, 12)) + PRESERVED_CHANNELS + tuple(range(26, 32))

    def mouth_program(self, **kwargs):
        built = build_mouth_input(
            ["中"], {"line.1.start": 0.5}, None, 3.0, line_ends=[2.0], **kwargs)
        return compile_mouth_program(built, 3.0)

    def test_overlay_only_writes_mouth_channels(self):
        program = self.mouth_program()
        rows = frames(90)
        changed = overlay_mouth_frames(rows, program)
        self.assertGreater(changed, 0)
        for index, row in enumerate(rows):
            values = row["positions"]
            self.assertEqual(len(values), 32)
            for channel in self.PRESERVED:
                self.assertEqual(values[channel], 0.5, msg=f"frame {index} channel {channel}")
            for value in values:
                self.assertTrue(math.isfinite(value))
                self.assertTrue(0.0 <= value <= 1.0)
        inside = range(15, 61)
        for index in range(90):
            if index not in inside:
                self.assertEqual(rows[index]["positions"], [0.5] * 32,
                                 msg=f"frame {index} outside the clip changed")
        self.assertEqual(rows[15]["positions"], [0.5] * 32)
        self.assertEqual(rows[60]["positions"], [0.5] * 32)
        moved = [channel for channel in DEFAULT_CHANNELS
                 if any(abs(rows[index]["positions"][channel] - 0.5) > 1e-6
                        for index in inside)]
        self.assertTrue(moved, "at least one mouth channel must move inside the clip")

    def test_base_is_preserved_and_returns_to_it(self):
        program = self.mouth_program()
        base = [0.2 + 0.02 * index for index in range(32)]
        rows = frames(90, base)
        overlay_mouth_frames(rows, program)
        self.assertEqual(rows[15]["positions"], base)  # first frame of the clip
        self.assertEqual(rows[60]["positions"], base)  # last frame of the clip
        self.assertEqual(rows[0]["positions"], base)
        self.assertEqual(rows[89]["positions"], base)
        for row in rows:
            for channel in self.PRESERVED:
                self.assertEqual(row["positions"][channel], base[channel])
            for value in row["positions"]:
                self.assertTrue(0.0 <= value <= 1.0)
        self.assertNotEqual(rows[40]["positions"], base)

    def test_single_pose_final_holds_through_the_hold_fraction(self):
        built = build_mouth_input(["啊"], {"line.1.start": 0.0}, None, 1.0)
        program = compile_mouth_program(built, 1.0)
        self.assertEqual(program["events"][0]["final"], "a")
        rows = frames(31)
        overlay_mouth_frames(rows, program)
        # attack 16.7%, hold 61.1%: the jaw is still wide open mid-clip.
        self.assertAlmostEqual(rows[15]["positions"][24], 0.76, places=6)
        self.assertAlmostEqual(rows[15]["positions"][25], 0.76, places=6)

    def test_calibrated_lips_write_extra_channels(self):
        program = self.mouth_program(calibrated_lips=True)
        rows = frames(60)
        overlay_mouth_frames(rows, program)
        for channel in (13, 14, 16, 19):
            self.assertTrue(
                any(abs(row["positions"][channel] - 0.5) > 1e-6 for row in rows),
                msg=f"calibrated channel {channel} never moved")

    def test_uang_opens_wider_and_holds_at_natural_syllable_lengths(self):
        from performance.modalities.face.base import NEUTRAL_FACE_32
        for char, reading in (("床", "chuang2"), ("光", "guang1")):
            for span in (.18, .30):
                with self.subTest(char=char, span=span):
                    built = build_mouth_input([char], {"line.1.start": 0.0},
                                             None, 1.0, line_ends=[span],
                                             polyphones={char: reading})
                    program = compile_mouth_program(built, 1.0)
                    rows = frames(31, NEUTRAL_FACE_32)
                    overlay_mouth_frames(rows, program)
                    for channel in (24, 25):
                        self.assertGreaterEqual(max(row["positions"][channel] for row in rows), .99)
                        self.assertGreaterEqual(sum(row["positions"][channel] >= .99 for row in rows), 2)
                    self.assertTrue(all(row["positions"][20] == NEUTRAL_FACE_32[20]
                                        and row["positions"][22] == NEUTRAL_FACE_32[22]
                                        for row in rows))

    def test_overlay_is_reproducible(self):
        program = self.mouth_program()
        first, second = frames(90), frames(90)
        self.assertEqual(overlay_mouth_frames(first, program),
                         overlay_mouth_frames(second, program))
        self.assertEqual(first, second)

    def test_intensity_scales_the_amplitude(self):
        rows_low, rows_full = frames(90), frames(90)
        low = build_mouth_input(["中"], {"line.1.start": 0.5}, None, 3.0,
                                line_ends=[2.0], intensity=0.25)
        overlay_mouth_frames(rows_full, self.mouth_program())
        low_program = compile_mouth_program(low, 3.0)
        overlay_mouth_frames(rows_low, low_program)
        peak_full = max(abs(row["positions"][18] - 0.5) for row in rows_full)
        peak_low = max(abs(row["positions"][18] - 0.5) for row in rows_low)
        self.assertGreater(peak_low, 1e-6)
        self.assertLess(peak_low, peak_full)

    def test_frames_must_be_well_formed(self):
        program = self.mouth_program()
        with self.assertRaises(ValueError):
            overlay_mouth_frames([{"t": 0.0, "positions": [0.5] * 31}], program)
        with self.assertRaises(ValueError):
            overlay_mouth_frames([{"t": 1.0, "positions": [0.5] * 32},
                                  {"t": 0.5, "positions": [0.5] * 32}], program)
        with self.assertRaises(ValueError):
            overlay_mouth_frames([{"t": 0.0, "positions": [1.5] * 32}], program)
        self.assertEqual(overlay_mouth_frames([], program), 0)


class LocalBilabialClosureTests(unittest.TestCase):
    """b/p/m press the lips shut before the vowel opens."""

    def test_invalid_mode_or_disabled_local_closure_is_rejected(self):
        authoring = build_mouth_input(["妈"], {"line.1.start": 0.0}, None, 1.0,
                                     polyphones={"妈": "ma1"})
        program = compile_mouth_program(authoring, 1.0)
        for edit in ({"bilabial_closure_mode": "unknown"}, {"bilabial_closure": False}):
            with self.subTest(edit=edit):
                bad_input = {**authoring, **edit}
                with self.assertRaises(ValueError):
                    compile_mouth_program(bad_input, 1.0)
                bad_program = {**program, **edit}
                with self.assertRaises(ValueError):
                    validate_mouth_program(bad_program, 1.0)

    READINGS = {"白": "bai2", "跑": "pao3", "妈": "ma1", "春": "chun1",
                "啊": "a1", "安": "an1"}

    def program(self, char, reading, span=0.5, calibrated_lips=False):
        built = build_mouth_input(
            [char], {"line.1.start": 0.0}, None, 1.0, line_ends=[span],
            polyphones={char: reading}, calibrated_lips=calibrated_lips)
        return compile_mouth_program(built, 1.0)

    def test_initial_from_syllable(self):
        cases = {"bai2": "b", "pao3": "p", "ma1": "m", "fan1": "f",
                 "de2": "d", "zhong1": "zh", "shui3": "sh",
                 "a1": "", "er2": "", "an1": "", "yi1": "",
                 "wu3": "", "yu2": "", "huar1": "h", "mian2": "m"}
        for syllable, expected in cases.items():
            with self.subTest(syllable=syllable):
                self.assertEqual(initial_from_syllable(syllable), expected)
        self.assertEqual(BILABIALS, frozenset(("b", "p", "m")))

    def test_only_bilabials_get_a_closure(self):
        built = build_mouth_input(
            ["白跑妈春安啊"], {"line.1.start": 0.0}, None, 2.4,
            polyphones=self.READINGS)
        program = compile_mouth_program(built, 2.4)
        closure = {e["char"]: e["closure_s"] for e in program["events"]}
        self.assertAlmostEqual(closure["白"], CLOSURE_SECONDS["b"])
        self.assertAlmostEqual(closure["跑"], CLOSURE_SECONDS["p"])
        self.assertAlmostEqual(closure["妈"], CLOSURE_SECONDS["m"])
        self.assertGreater(closure["妈"], closure["白"])  # m keeps the murmur
        for char in ("春", "安", "啊"):
            self.assertEqual(closure[char], 0.0)
        initials = {c["char"]: c["initial"] for c in built["clips"]}
        self.assertEqual(initials["白"], "b")
        self.assertEqual(initials["春"], "ch")
        self.assertIsNone(initials["安"])

    def test_lips_are_shut_at_the_front_of_a_bilabial_clip(self):
        program = self.program("妈", "ma1")
        rows = frames(31)
        overlay_mouth_frames(rows, program)
        # 0.5 s clip, 80 ms closure: frame 2 (66.7 ms) is inside the press.
        pressed = rows[2]["positions"]
        self.assertAlmostEqual(pressed[24], 0.0, places=6)
        self.assertAlmostEqual(pressed[25], 0.0, places=6)
        self.assertAlmostEqual(pressed[12], 0.14, places=6)
        self.assertAlmostEqual(pressed[15], 0.14, places=6)
        self.assertAlmostEqual(pressed[17], 0.46, places=6)
        self.assertLess(pressed[12], 0.20)  # upper lip pressed below rest
        # ...then the vowel opens and reaches the same peak as without a closure.
        self.assertGreater(rows[4]["positions"][24], 0.3)
        self.assertAlmostEqual(max(row["positions"][24] for row in rows), 0.76, places=6)
        self.assertEqual(rows[0]["positions"], [0.5] * 32)
        self.assertEqual(rows[15]["positions"], [0.5] * 32)

    def test_open_vowel_without_bilabial_never_presses(self):
        program = self.program("啊", "a1")
        self.assertEqual(program["events"][0]["closure_s"], 0.0)
        rows = frames(31)
        overlay_mouth_frames(rows, program)
        self.assertGreater(rows[1]["positions"][24], 0.0)
        self.assertGreater(rows[2]["positions"][24], 0.3)
        self.assertTrue(all(row["positions"][12] >= 0.20 - 1e-9 for row in rows))

    def test_short_clip_keeps_most_of_the_vowel(self):
        program = self.program("白", "bai2", span=0.10)
        event = program["events"][0]
        self.assertAlmostEqual(event["closure_s"], 0.10 * MAX_CLOSURE_FRACTION)
        self.assertLess(event["closure_s"], CLOSURE_SECONDS["b"])
        rows = [{"t": i / 30, "positions": [0.5] * 32} for i in range(31)]
        overlay_mouth_frames(rows, program)
        self.assertAlmostEqual(rows[1]["positions"][24], 0.0, places=6)  # still shut
        self.assertGreater(rows[2]["positions"][24], 0.05)  # vowel still shows

    def test_calibrated_lips_also_press(self):
        program = self.program("跑", "pao3", calibrated_lips=True)
        rows = frames(31)
        overlay_mouth_frames(rows, program)
        pressed = rows[2]["positions"]
        for channel in (13, 16, 19):
            self.assertLess(pressed[channel], 0.50)

    def test_program_reports_and_validates_the_initial(self):
        program = self.program("妈", "ma1")
        event = program["events"][0]
        self.assertEqual(event["initial"], "m")
        self.assertGreater(event["closure_s"], 0)
        validate_mouth_program(program, 1.0)
        bad_initial = copy.deepcopy(program)
        bad_initial["events"][0]["initial"] = "zz"
        with self.assertRaises(ValueError):
            validate_mouth_program(bad_initial, 1.0)
        bad_span = copy.deepcopy(program)
        bad_span["events"][0]["closure_s"] = 99.0
        with self.assertRaises(ValueError):
            validate_mouth_program(bad_span, 1.0)
        built = build_mouth_input(["妈"], {"line.1.start": 0.0}, None, 1.0,
                                  polyphones=self.READINGS)
        built["clips"][0]["initial"] = "zz"
        with self.assertRaises(ValueError):
            compile_mouth_program(built, 1.0)

    def test_old_programs_without_initial_still_overlay(self):
        program = self.program("妈", "ma1")
        legacy = copy.deepcopy(program)
        for event in legacy["events"]:
            event.pop("initial", None)
            event.pop("closure_s", None)
        validate_mouth_program(legacy, 1.0)
        rows = frames(31)
        overlay_mouth_frames(rows, legacy)  # no closure, never raises
        self.assertGreater(rows[1]["positions"][24], 0.0)

    def test_fractional_microsecond_boundaries_compile_to_valid_closure(self):
        for pinyin in ("ba1", "pa1", "ma1"):
            for start, end in ((11.8688125, 12.1610625), (18.685, 18.9849375)):
                with self.subTest(pinyin=pinyin, start=start, end=end):
                    authoring = build_mouth_input(
                        ["字"], {"line.1.start": start}, None, 20.0,
                        line_ends=[end], polyphones={"字": pinyin})
                    program = compile_mouth_program(authoring, 20.0)
                    validate_mouth_program(program, 20.0)
                    event = program["events"][0]
                    self.assertEqual(event["closure_s"],
                                     round(min(CLOSURE_SECONDS[pinyin[0]],
                                               event["duration_s"] * MAX_CLOSURE_FRACTION), 6))


if __name__ == "__main__":
    unittest.main()
