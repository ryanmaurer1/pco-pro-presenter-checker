import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import check  # noqa: E402


def secs(*pairs):
    return [{"name": n, "words": check.words(t)} for n, t in pairs]


class Normalising(unittest.TestCase):
    def test_case_punctuation_and_quotes_ignored(self):
        self.assertEqual(check.words("Wing your flight o’er all the earth;"),
                         check.words("wing your flight o'er all the earth"))

    def test_apostrophe_elisions_are_cosmetic(self):
        self.assertTrue(check.cosmetic(["myst'ry"], ["mystery"]))
        self.assertTrue(check.cosmetic(["ev'ry"], ["every"]))
        self.assertTrue(check.cosmetic(["a", "live"], ["alive"]))

    def test_real_wording_changes_are_not_cosmetic(self):
        self.assertFalse(check.cosmetic(["hosts"], ["host"]))
        self.assertFalse(check.cosmetic(["heav'n", "born"], ["heavenly"]))
        self.assertFalse(check.cosmetic(["lamb"], ["ass"]))


class ParsingPco(unittest.TestCase):
    def test_sequence_expands_repeats_and_skips_empty_sections(self):
        arr = {
            "lyrics": "Intro\n\nVerse 1\nline one\n\nChorus\nsing out\n\nVerse 2\nline two\n\nChorus\n",
            "sequence_full": [{"label": "Intro", "number": 1}, {"label": "Verse", "number": 1},
                              {"label": "Chorus", "number": 1}, {"label": "Verse", "number": 2},
                              {"label": "Chorus", "number": 1}],
        }
        got, warns, _ = check.expected_sections(arr)
        self.assertEqual([s["name"] for s in got], ["Verse 1", "Chorus 1", "Verse 2", "Chorus 1"])
        self.assertEqual(warns, [])

    def test_header_then_blank_line_then_body(self):
        arr = {"lyrics": "Verse 1\n\nJoy to the world\n\nVerse 2\n\nJoy to the earth\n", "sequence_full": []}
        got, _, _ = check.expected_sections(arr)
        self.assertEqual([s["name"] for s in got], ["Verse 1", "Verse 2"])

    def test_direction_lines_are_not_lyrics(self):
        arr = {"lyrics": "Verse 1\nsing\n<i>(repeat last line 3x)</i>\n", "sequence_full": []}
        got, _, notes = check.expected_sections(arr)
        self.assertEqual(got[0]["words"], ["sing"])
        self.assertTrue(notes)

    def test_sequence_naming_missing_lyrics_is_a_note_not_an_error(self):
        arr = {"lyrics": "Verse 1\nsing\n", "sequence_full": [{"label": "Verse", "number": 1},
                                                              {"label": "Bridge", "number": 1}]}
        got, warns, notes = check.expected_sections(arr)
        self.assertEqual(len(got), 1)
        self.assertEqual(warns, [])
        self.assertTrue(notes)


class Comparing(unittest.TestCase):
    base = [("Verse 1", "Amazing grace how sweet the sound"), ("Chorus 1", "My chains are gone")]

    def test_identical_passes(self):
        issues, _ = check.compare(secs(*self.base), secs(*self.base))
        self.assertEqual(issues, [])

    def test_grouping_and_line_breaks_do_not_matter(self):
        one_block = secs(("", "Amazing grace\nhow sweet the sound, my chains are gone"))
        issues, _ = check.compare(secs(*self.base), one_block)
        self.assertEqual(issues, [])

    def test_changed_word_is_found_and_located(self):
        pp = secs(("Verse 1", "Amazing grace how sweet the sounds"), self.base[1])
        issues, _ = check.compare(secs(*self.base), pp)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["section"], "Verse 1")
        self.assertEqual(issues[0]["kind"], "changed")
        self.assertEqual((issues[0]["pco"], issues[0]["pp"]), ("sound", "sounds"))

    def test_missing_section_is_found(self):
        issues, _ = check.compare(secs(*self.base, ("Chorus 1", "My chains are gone")), secs(*self.base))
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["kind"], "missing")
        self.assertEqual(issues[0]["pco"], "my chains are gone")

    def test_a_whole_missing_section_is_marked_whole(self):
        issues, _ = check.compare(secs(*self.base, ("Chorus 2", "My chains are gone")), secs(*self.base))
        self.assertTrue(issues[0]["whole"])

    def test_missing_words_inside_a_section_are_not_marked_whole(self):
        pco = secs(("Verse 3", "Hail the heaven born prince of peace hark the herald angels sing"))
        pp = secs(("Verse 3", "Hail the heaven born prince of peace"))
        issues, _ = check.compare(pco, pp)
        self.assertEqual(issues[0]["kind"], "missing")
        self.assertFalse(issues[0]["whole"])

    def test_wrong_order_is_found(self):
        issues, _ = check.compare(secs(*self.base), secs(self.base[1], self.base[0]))
        self.assertTrue(issues)

    def test_rewritten_verse_is_one_difference_not_fragments(self):
        pco = secs(("Verse 3", "Sinners wrung with true repentance doomed for guilt to endless pains justice now revokes the sentence mercy calls you break your chains"))
        pp = secs(("Verse 3", "Sages leave your contemplations brighter visions beam afar seek the great desire of nations ye have seen his natal star"))
        issues, _ = check.compare(pco, pp)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["kind"], "changed")

    def test_distant_differences_stay_separate(self):
        text = "one two three four five six seven eight nine ten"
        pco = secs(("Verse 1", text))
        pp = secs(("Verse 1", text.replace("two", "2x").replace("nine", "9x")))
        issues, _ = check.compare(pco, pp)
        self.assertEqual(len(issues), 2)

    def test_issue_records_which_sections_it_touches(self):
        pco = [{"name": n, "words": check.words(x), "lines": [x]} for n, x in
               (("Verse 1", "one two three"), ("Chorus 1", "four five six"), ("Verse 2", "seven eight nine"))]
        pp = [{"name": "", "words": check.words("one two three four five six seven eight nope"), "lines": []}]
        issues, _ = check.compare(pco, pp)
        self.assertEqual((issues[0]["first"], issues[0]["last"]), (2, 2))

    def test_expected_sections_keep_original_lines(self):
        arr = {"lyrics": "Verse 1\nWing your flight o’er all the earth;\n", "sequence_full": []}
        got, _, _ = check.expected_sections(arr)
        self.assertEqual(got[0]["lines"], ["Wing your flight o’er all the earth;"])

    def test_extra_section_is_found(self):
        issues, _ = check.compare(secs(*self.base), secs(*self.base, ("Chorus 1", "My chains are gone")))
        self.assertEqual([i["kind"] for i in issues], ["extra"])

    def test_issue_can_be_described_in_one_line(self):
        pp = secs(("Verse 1", "Amazing grace how sweet the sounds"), self.base[1])
        issues, _ = check.compare(secs(*self.base), pp)
        self.assertIn("Verse 1 (PCO position 1)", check.describe(issues[0]))

    def test_apostrophe_spelling_ignored(self):
        pp = secs(("Verse 1", "Amazing grace how sweet the sound"), ("Chorus 1", "My chains are gone"))
        pco = secs(("Verse 1", "Amazing grace how sweet the sound"), ("Chorus 1", "My chains are gon'e"))
        self.assertEqual(check.compare(pco, pp)[0], [])



class FindingTheRightGroup(unittest.TestCase):
    LIBRARY = [
        {"name": "Verse 3", "words": check.words("sages leave your contemplations brighter visions beam afar")},
        {"name": "Verse 5", "words": check.words("sinners wrung with true repentance doomed for guilt to endless pains")},
        {"name": "Chorus", "words": check.words("come and worship come and worship worship christ the newborn king")},
    ]

    def sec(self, name, text):
        return {"name": name, "words": check.words(text)}

    def test_pco_verse_3_is_found_as_propresenters_verse_5(self):
        pco = [self.sec("Verse 3", "Sinners wrung with true repentance doomed for guilt to endless pains")]
        pp = [{"name": "Verse 3", "words": self.LIBRARY[0]["words"]}]
        issues, _ = check.compare(pco, pp)
        check.locate_elsewhere(issues, pco, self.LIBRARY)
        self.assertEqual(issues[0]["elsewhere"], [{"section": "Verse 3", "group": "Verse 5"}])

    def test_same_named_group_with_a_typo_is_not_called_a_mislabel(self):
        pco = [self.sec("Verse 5", "Sinners wrung with true repentance doomed for guilt to endless pain")]
        pp = [{"name": "Verse 5", "words": self.LIBRARY[1]["words"]}]
        issues, _ = check.compare(pco, pp)
        check.locate_elsewhere(issues, pco, self.LIBRARY)
        self.assertNotIn("elsewhere", issues[0])

    def test_chorus_and_chorus_1_are_the_same_name(self):
        self.assertEqual(check.norm_name("Chorus 1"), check.norm_name("Chorus"))
        self.assertNotEqual(check.norm_name("Verse 3"), check.norm_name("Verse 5"))
        self.assertNotEqual(check.norm_name("Chorus 2"), check.norm_name("Chorus"))

    def test_suggested_groups_in_playback_order(self):
        pco = [self.sec("Verse 3", "Sinners wrung with true repentance doomed for guilt to endless pains"),
               self.sec("Chorus 1", "Come and worship come and worship worship Christ the newborn King")]
        self.assertEqual(check.suggest_groups(pco, self.LIBRARY), ["Verse 5", "Chorus"])

    def test_no_suggestion_when_a_section_is_nowhere(self):
        pco = [self.sec("Verse 9", "words that appear nowhere in the song at all")]
        self.assertIsNone(check.suggest_groups(pco, self.LIBRARY))


class MarkingDifferencesOk(unittest.TestCase):
    ISSUE = {"kind": "changed", "pco": "lamb", "pp": "ass"}

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.old = check.IGNORE_PATH
        check.IGNORE_PATH = os.path.join(self.dir, "ignored.json")

    def tearDown(self):
        check.IGNORE_PATH = self.old

    def test_marking_and_undoing(self):
        key = check.issue_key("What Child Is This", self.ISSUE)
        self.assertEqual(check.load_ignored(), set())
        check.set_ignored(key, True)
        self.assertIn(key, check.load_ignored())
        check.set_ignored(key, False)
        self.assertEqual(check.load_ignored(), set())

    def test_the_key_ignores_case_in_the_title_but_not_in_the_words(self):
        self.assertEqual(check.issue_key("WHAT child is this", self.ISSUE), check.issue_key("what child is this", self.ISSUE))
        changed = dict(self.ISSUE, pp="donkey")
        self.assertNotEqual(check.issue_key("x", self.ISSUE), check.issue_key("x", changed))

    def test_a_different_song_is_a_different_difference(self):
        self.assertNotEqual(check.issue_key("Song A", self.ISSUE), check.issue_key("Song B", self.ISSUE))

    def test_a_missing_or_damaged_file_means_nothing_is_ignored(self):
        open(check.IGNORE_PATH, "w").write("{not json")
        self.assertEqual(check.load_ignored(), set())


class NamingTheService(unittest.TestCase):
    def test_plan_names_get_their_day(self):
        self.assertEqual(check.plan_day("December 20, 2026"), "Sunday, December 20")
        self.assertEqual(check.plan_day("December 24, 2026"), "Thursday, December 24")

    def test_anything_else_falls_back(self):
        self.assertIsNone(check.plan_day("December 24 & 25, 2026"))


class StartingFresh(unittest.TestCase):
    def test_a_few_small_differences_are_fixed_in_place(self):
        self.assertFalse(check.needs_fresh_start(0.99, 1))
        self.assertFalse(check.needs_fresh_start(0.93, 3))

    def test_many_differences_or_a_very_different_song_mean_start_over(self):
        self.assertTrue(check.needs_fresh_start(0.93, 4))
        self.assertTrue(check.needs_fresh_start(0.69, 2))

    def test_a_matching_song_never_needs_it(self):
        self.assertFalse(check.needs_fresh_start(0.5, 0))


class ProPresenterStatus(unittest.TestCase):
    URL = "http://localhost:1025"

    def status(self, up=(), running=True, enabled=True, port=1025):
        return check.propresenter_status(
            self.URL,
            probe=lambda u: u in up,
            running=lambda: running,
            prefs=lambda: {"enabled": enabled, "port": port},
        )

    def test_on(self):
        self.assertEqual(self.status(up=[self.URL])["state"], "on")

    def test_not_running(self):
        self.assertEqual(self.status(running=False)["state"], "not_running")

    def test_running_with_network_off(self):
        st = self.status(enabled=False)
        self.assertEqual(st["state"], "off")
        self.assertIn("Enable Network", st["message"])

    def test_port_changed_is_detected_and_offered(self):
        st = self.status(up=["http://localhost:1026"], port=1026)
        self.assertEqual((st["state"], st["alt_url"]), ("port_changed", "http://localhost:1026"))

    def test_enabled_but_silent(self):
        self.assertEqual(self.status()["state"], "not_answering")

    def test_remote_url_is_not_diagnosed_from_local_settings(self):
        st = check.propresenter_status("http://studio-mac.local:1025", probe=lambda u: False)
        self.assertEqual(st["state"], "unreachable")


if __name__ == "__main__":
    unittest.main()
