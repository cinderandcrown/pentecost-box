import pytest

from conftest import FIX
from pentecost_box.scripture.importers import read_reftab, read_usfm, read_vpl
from pentecost_box.scripture.matcher import ScriptureMatcher
from pentecost_box.scripture.numbers import words_to_digits
from pentecost_box.scripture.refparse import find_refs
from pentecost_box.scripture.store import BibleInfo, BibleStore


@pytest.mark.parametrize("text,label", [
    ("Turn with me to John three sixteen.", "John 3:16"),
    ("Romans chapter eight verse twenty-eight says", "Romans 8:28"),
    ("second Corinthians five seventeen", "2 Corinthians 5:17"),
    ("Psalm one hundred nineteen verse one hundred five", "Psalm 119:105"),
    ("Jn 3:16-18", "John 3:16-18"),
    ("first John one nine", "1 John 1:9"),
    ("Acts 2:1 through 4", "Acts 2:1-4"),
    ("Is 53:5", "Isaiah 53:5"),
    ("open your Bibles to Jude 3", "Jude 3"),
])
def test_refs_found(text, label):
    assert [r.label for r in find_refs(text)] == [label]


@pytest.mark.parametrize("text", ["John said it is 5 o clock", "Mark my words, 10 people came",
                                  "it is 53 percent", "Job 12 openings this week", "we sang song 4"])
def test_no_false_refs(text):
    assert find_refs(text) == []


def test_numbers():
    assert words_to_digits("three sixteen") == "3 16"
    assert words_to_digits("eight twenty-eight") == "8 28"
    assert words_to_digits("a hundred and fifty") == "150"


def _store(tmp_path):
    s = BibleStore(tmp_path / "b.db")
    s.add_bible(BibleInfo("KJV", "en", "KJV", "KJV", "PD", "public domain", "t", "eng", 0), read_vpl(FIX / "kjv_sample.vpl.txt"))
    return s


def test_vpl_and_lookup(tmp_path):
    s = _store(tmp_path)
    assert s.verse("KJV", "PSA.23.1") == "The LORD is my shepherd; I shall not want."
    assert s.bibles()[0].verses == 4


def test_usfm_cleaning(tmp_path):
    (tmp_path / "43JHN.usfm").write_text("\\id JHN test\n\\c 3\n\\s1 Heading\n\\p\n\\v 16 For \\w God|strong=\"G2316\"\\w* so loved"
                                         "\\f + \\fr 3:16 \\ft note\\f* the world.\n\\v 17 Next verse.", "utf-8")
    vs = list(read_usfm(tmp_path))
    assert vs[0] == ("JHN", 3, 16, "For God so loved the world.")
    assert vs[1][2] == 17


def test_reftab(tmp_path):
    p = tmp_path / "bsb.txt"
    p.write_text("Verse\tBerean Standard Bible\nGenesis 1:1\tIn the beginning God created the heavens and the earth.\n"
                 "1 John 1:9\tIf we confess our sins...\n", "utf-8")
    vs = list(read_reftab(p))
    assert vs[0][:3] == ("GEN", 1, 1) and vs[1][:3] == ("1JN", 1, 9)


def test_quote_detection(tmp_path):
    m = ScriptureMatcher(_store(tmp_path), "KJV")
    q = m.quotes("and as Paul wrote we know that all things work together for good to them that love God")
    assert q and q.vids == ["ROM.8.28"]          # a partial quote (16 of 24 words, in a row)
    assert m.quotes("we know that all of you love good coffee and work hard") is None


def test_planned_verses(tmp_path):
    m = ScriptureMatcher(_store(tmp_path), "KJV")
    assert m.set_planned_from_text("Sermon: John 3:16-17. Then Romans 8:28.") == ["JHN.3.16", "JHN.3.17", "ROM.8.28"]


# ---- v2: duplicate cards, overlap false matches, chapter cards -----------------------------------
BSB = [("JHN", 3, 15, "that everyone who believes in Him may have eternal life."),
       ("JHN", 3, 16, "For God so loved the world that He gave His one and only Son, that everyone who believes in Him "
                       "shall not perish but have eternal life."),
       ("ROM", 8, 28, "And we know that God works all things together for the good of those who love Him, who are "
                       "called according to His purpose."),
       ("PSA", 23, 1, "A Psalm of David. The LORD is my shepherd; I shall not want.")]


def _bsb(tmp_path):
    s = BibleStore(tmp_path / "bsb.db")
    s.add_bible(BibleInfo("BSB", "en", "BSB", "BSB", "PD", "public domain", "t", "eng", 0), BSB)
    return s


def test_overlap_phrase_is_not_the_shorter_verse(tmp_path):
    m = ScriptureMatcher(_bsb(tmp_path), "BSB")
    # the pastor says only the second half of John 3:16; John 3:15 shares most of those words
    q = m.quotes("that everyone who believes in him shall not perish but have eternal life.", now=100)
    assert q and q.vids == ["JHN.3.16"]


def test_short_overlap_alone_is_not_a_quote(tmp_path):
    m = ScriptureMatcher(_bsb(tmp_path), "BSB")
    assert m.quotes("we all hope that everyone who believes will have eternal life one day soon", now=100) is None


def test_announced_reference_is_preferred(tmp_path):
    m = ScriptureMatcher(_bsb(tmp_path), "BSB")
    m.references("Please turn to John 3:15.", now=100)
    q = m.quotes("that everyone who believes in him shall not perish but have eternal life.", now=105)
    assert q and q.vids == ["JHN.3.15"]          # the announced verse wins over the better word match


def test_reference_and_quote_of_the_same_verse_give_one_card(tmp_path):
    m = ScriptureMatcher(_bsb(tmp_path), "BSB")
    [ref] = m.references("John 3:16", now=100)
    assert m.claim(ref.vids, now=100) is True
    q = m.quotes("for god so loved the world that he gave his one and only son that everyone who believes in him "
                 "shall not perish but have eternal life", now=113)
    assert q.vids == ["JHN.3.16"]
    assert m.claim(q.vids, now=113) is False      # same verse, 13 s later
    assert m.claim(q.vids, now=200) is True       # a new card after the window


def test_chapter_card_dropped_when_a_verse_card_covers_it(tmp_path):
    m = ScriptureMatcher(_bsb(tmp_path), "BSB")
    [ch] = m.references("Romans chapter 8", now=100)
    assert ch.vids == []
    m.hold_chapter(ch, now=100)
    assert m.release_chapters(now=105) == []      # still waiting
    [v] = m.references("Romans 8:28", now=107)
    assert m.claim(v.vids, now=107)
    assert m.release_chapters(now=120) == []      # covered: the chapter-only card never shows


def test_chapter_card_shows_when_nothing_covers_it(tmp_path):
    m = ScriptureMatcher(_bsb(tmp_path), "BSB")
    [ch] = m.references("Turn to Romans chapter 8", now=100)
    m.hold_chapter(ch, now=100)
    assert [x.label for x in m.release_chapters(now=113)] == ["Romans 8"]
    m.hold_chapter(ch, now=120)                   # a verse card shown earlier also suppresses it
    m.claim(["ROM.8.28"], now=121)
    assert m.release_chapters(now=140) == []
