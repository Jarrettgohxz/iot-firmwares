"""The model's markdown, rendered as it streams (NOTES-SIMPLE.txt section 5)."""

from __future__ import annotations

import random
import re
import unittest

from iotsec.markdown import (BOLD_OFF, BOLD_ON, GRAY_OFF, GRAY_ON, ITALIC_OFF,
                             ITALIC_ON, Prose)

ANSI = re.compile(r"\x1b\[[0-9;]*m")

DOCUMENT = """\
# Firmware

The header is **64 bytes** and the magic is `hsqs`.

- squashfs at *0x1a0000*
- gzip at *0x2b0000*

```sh
binwalk -e firmware.bin
```

a_b_c and __strong__ and *em*, then 2*3*4 and snake_case_name

`iotsec/buffer.py` and `iotsec/console.py`
"""


def run(text, style=True, margin=""):
    prose = Prose(style, margin)
    return prose.feed(text) + prose.finish()


def streamed(text, chunks, style=True, margin=""):
    prose = Prose(style, margin)
    out = []
    for chunk in chunks:
        out.append(prose.feed(chunk))
    out.append(prose.finish())
    return "".join(out)


def sized(text, size):
    return [text[index:index + size] for index in range(0, len(text), size)]


def random_chunks(text, rng):
    out = []
    index = 0
    while index < len(text):
        step = rng.randint(1, 12)
        out.append(text[index:index + step])
        index += step
    return out


class BlockTest(unittest.TestCase):

    def test_a_heading_loses_its_hashes_and_is_bold(self):
        self.assertEqual(run("# Firmware\n"), BOLD_ON + "Firmware" + BOLD_OFF + "\n")

    def test_a_bullet_becomes_a_dot_and_keeps_its_indent(self):
        self.assertEqual(run("  - squashfs\n"), "  • squashfs\n")

    def test_a_rule_is_dimmed(self):
        self.assertEqual(run("---\n"), GRAY_ON + "---" + GRAY_OFF + "\n")

    def test_a_fence_loses_both_its_lines_and_its_code_is_dimmed(self):
        text = "```sh\nbinwalk -e\n```\n"
        self.assertEqual(run(text),
                         GRAY_ON + "binwalk -e" + GRAY_OFF + "\n")

    def test_a_dash_inside_prose_is_not_a_bullet(self):
        self.assertEqual(run("see - that\n"), "see - that\n")

    def test_a_numbered_list_is_left_as_typed(self):
        self.assertEqual(run("1. first\n2. second\n"), "1. first\n2. second\n")

    def test_a_table_is_left_as_typed(self):
        text = "| offset | size |\n| ------ | ---- |\n"
        self.assertEqual(run(text), text)


class InlineTest(unittest.TestCase):

    def test_bold_is_styled_either_way_it_is_spelled(self):
        self.assertEqual(run("**bold**\n"), BOLD_ON + "bold" + BOLD_OFF + "\n")
        self.assertEqual(run("__bold__\n"), BOLD_ON + "bold" + BOLD_OFF + "\n")

    def test_italic_is_styled_either_way_it_is_spelled(self):
        self.assertEqual(run("*em*\n"), ITALIC_ON + "em" + ITALIC_OFF + "\n")
        self.assertEqual(run("_em_\n"), ITALIC_ON + "em" + ITALIC_OFF + "\n")

    def test_a_code_span_is_dimmed_and_loses_its_backticks(self):
        self.assertEqual(run("run `binwalk -e`\n"),
                         "run " + GRAY_ON + "binwalk -e" + GRAY_OFF + "\n")

    def test_underscores_inside_an_identifier_are_not_italic(self):
        self.assertEqual(run("snake_case_name\n"), "snake_case_name\n")

    def test_a_asterisk_inside_arithmetic_is_not_italic(self):
        self.assertEqual(run("3 * 4 = 12\n"), "3 * 4 = 12\n")

    def test_a_marker_that_never_closes_is_left_as_written(self):
        self.assertEqual(run("some **unclosed bold\n"), "some **unclosed bold\n")


class StreamingTest(unittest.TestCase):

    def test_every_chunk_boundary_renders_the_same_document(self):
        reference = run(DOCUMENT)
        for size in range(1, len(DOCUMENT) + 1):
            self.assertEqual(streamed(DOCUMENT, sized(DOCUMENT, size)), reference,
                             "chunk size %d" % size)

    def test_chunkings_that_do_not_divide_evenly_render_the_same_document(self):
        reference = run(DOCUMENT)
        rng = random.Random(20261007)
        for _ in range(500):
            self.assertEqual(streamed(DOCUMENT, random_chunks(DOCUMENT, rng)),
                             reference)

    def test_a_marker_split_across_two_chunks_is_still_styled(self):
        self.assertEqual(streamed("hi **bold** there\n", ["hi **bo", "ld** there\n"]),
                         "hi " + BOLD_ON + "bold" + BOLD_OFF + " there\n")

    def test_a_marker_is_not_written_until_its_pair_can_arrive(self):
        prose = Prose(True)
        self.assertEqual(prose.feed("hi **bo"), "hi ")
        self.assertEqual(prose.feed("ld** there"),
                         BOLD_ON + "bold" + BOLD_OFF + " there")
        self.assertEqual(prose.finish(), "")

    def test_a_fence_split_across_chunks_loses_nothing_and_leaks_nothing(self):
        self.assertEqual(streamed("```sh\nbinwalk -e\n```\n",
                                  ["`", "``sh\nbin", "walk -e\n`", "``\n"]),
                         GRAY_ON + "binwalk -e" + GRAY_OFF + "\n")

    def test_a_settled_line_reaches_the_screen_before_its_newline(self):
        prose = Prose(True)
        self.assertEqual(prose.feed("the header is **64 bytes** and the"),
                         "the header is " + BOLD_ON + "64 bytes" + BOLD_OFF
                         + " and the")


class MarginTest(unittest.TestCase):

    def test_every_line_of_the_reply_is_indented(self):
        lines = run(DOCUMENT, margin="  ").splitlines()
        self.assertEqual([line for line in lines if line and not line.startswith("  ")],
                         [])

    def test_a_blank_line_stays_blank_rather_than_becoming_spaces(self):
        self.assertIn("\n\n", run("one\n\ntwo\n", margin="  "))
        self.assertNotIn("  \n", run("one\n\ntwo\n", margin="  "))

    def test_the_margin_sits_outside_the_colour_of_a_fenced_line(self):
        self.assertEqual(run("```\ncode\n```\n", margin="  "),
                         "  " + GRAY_ON + "code" + GRAY_OFF + "\n")

    def test_the_margin_survives_every_chunk_boundary(self):
        reference = run(DOCUMENT, margin="  ")
        for size in range(1, len(DOCUMENT) + 1):
            self.assertEqual(streamed(DOCUMENT, sized(DOCUMENT, size), margin="  "),
                             reference, "chunk size %d" % size)

    def test_there_is_no_margin_unless_one_is_asked_for(self):
        self.assertEqual(run("hello\n"), "hello\n")


class PlainTest(unittest.TestCase):

    def test_without_a_terminal_nothing_is_escaped(self):
        self.assertNotIn("\x1b", run(DOCUMENT, style=False))

    def test_without_a_terminal_the_visible_text_is_the_same(self):
        self.assertEqual(run(DOCUMENT, style=False), ANSI.sub("", run(DOCUMENT)))
