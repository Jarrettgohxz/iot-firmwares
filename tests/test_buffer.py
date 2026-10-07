"""The rolling buffer: partial lines, elision, ANSI, and chrome exclusion."""

from __future__ import annotations

import io
import unittest

from iotsec.buffer import OutputBuffer, strip_ansi
from iotsec.console import Console


class WriteChunkTest(unittest.TestCase):

    def test_a_partial_line_is_not_committed_until_its_newline(self):
        buffer = OutputBuffer()
        buffer.write_chunk("hel")
        buffer.write_chunk("lo")
        self.assertEqual(len(buffer), 1)
        buffer.write_chunk("\n")
        self.assertEqual(buffer.snapshot(), "hello")
        self.assertEqual(len(buffer), 1)

    def test_one_chunk_with_many_lines_commits_them_all(self):
        buffer = OutputBuffer()
        buffer.write_chunk("a\nb\nc")
        self.assertEqual(buffer.snapshot(), "a\nb\nc")

    def test_an_empty_chunk_changes_nothing(self):
        buffer = OutputBuffer()
        buffer.write_chunk("")
        self.assertEqual(len(buffer), 0)
        self.assertEqual(buffer.snapshot(), "")

    def test_the_bounded_deque_drops_the_oldest_lines(self):
        buffer = OutputBuffer(maxlen=3)
        buffer.write_chunk("1\n2\n3\n4\n5\n")
        self.assertEqual(buffer.snapshot(), "3\n4\n5")


class RecordTest(unittest.TestCase):

    def test_record_commits_a_pending_fragment_first(self):
        buffer = OutputBuffer()
        buffer.write_chunk("half")
        buffer.record("> whoami")
        self.assertEqual(buffer.snapshot(), "half\n> whoami")


class SnapshotTest(unittest.TestCase):

    def test_it_keeps_only_the_last_max_lines(self):
        buffer = OutputBuffer()
        buffer.write_chunk("\n".join("line%d" % n for n in range(10)) + "\n")
        text = buffer.snapshot(max_lines=3)
        self.assertEqual(text, "line7\nline8\nline9")

    def test_it_elides_the_middle_and_says_how_much_it_dropped(self):
        buffer = OutputBuffer()
        buffer.write_chunk("\n".join("x" * 40 for _ in range(40)) + "\n")
        text = buffer.snapshot(max_lines=100, max_chars=200)
        self.assertIn("[elided", text)
        self.assertIn("lines]", text)
        self.assertLess(len(text), 400)
        self.assertTrue(text.startswith("x" * 40))
        self.assertTrue(text.endswith("x" * 40))

    def test_short_output_is_untouched(self):
        buffer = OutputBuffer()
        buffer.write_chunk("short\n")
        self.assertNotIn("elided", buffer.snapshot(max_lines=200,
                                                   max_chars=4000))


class AnsiTest(unittest.TestCase):

    def test_colour_is_stripped_at_read_time_not_write_time(self):
        buffer = OutputBuffer()
        buffer.write_chunk("\x1b[31mred\x1b[0m plain\n")
        self.assertEqual(buffer.snapshot(), "red plain")

    def test_the_other_escape_families_go_too(self):
        self.assertEqual(strip_ansi("\x1b]0;title\x07after"), "after")
        self.assertEqual(strip_ansi("\x1b(Bplain"), "plain")


class ClearTest(unittest.TestCase):

    def test_clear_empties_lines_and_the_pending_fragment(self):
        buffer = OutputBuffer()
        buffer.write_chunk("a\nb")
        buffer.clear()
        self.assertEqual(len(buffer), 0)
        self.assertEqual(buffer.snapshot(), "")


class ChromeTest(unittest.TestCase):
    def test_print_enters_the_buffer_and_show_does_not(self):
        buffer = OutputBuffer()
        stream = io.StringIO()
        console = Console(buffer=buffer, stream=stream)

        console.print("output line")
        console.show("chrome line")

        self.assertEqual(buffer.snapshot(), "output line")
        self.assertIn("output line", stream.getvalue())
        self.assertIn("chrome line", stream.getvalue())

    def test_a_console_without_a_buffer_still_writes(self):
        stream = io.StringIO()
        console = Console(stream=stream)
        console.print("hello")
        self.assertIn("hello", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
