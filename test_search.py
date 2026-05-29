"""
test_search.py — Unit and integration tests for the search kitten.

Run with:
    python -m pytest test_search.py -v
or:
    python test_search.py
"""

from __future__ import annotations

import io
import sys
import types
import unittest
from typing import List
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Inject a minimal kitty stub so search.py can be imported outside kitty.
# ---------------------------------------------------------------------------


def _make_kitty_stub() -> None:
    """Insert stub kitty modules into sys.modules before importing search."""
    kitty_pkg = types.ModuleType("kitty")
    kitty_pkg.boss = types.ModuleType("kitty.boss")  # type: ignore[attr-defined]
    kitty_pkg.boss.get_boss = lambda: None  # type: ignore[attr-defined]
    kitty_pkg.key_encoding = types.ModuleType("kitty.key_encoding")  # type: ignore[attr-defined]

    class _FakeKeyEvent:
        def __init__(self, key: str = "", mods: int = 0) -> None:
            self.key = key
            self.mods = mods

    kitty_pkg.key_encoding.KeyEvent = _FakeKeyEvent  # type: ignore[attr-defined]
    kitty_pkg.key_encoding.enter_key = None  # type: ignore[attr-defined]
    kitty_pkg.utils = types.ModuleType("kitty.utils")  # type: ignore[attr-defined]
    kitty_pkg.utils.get_editor = lambda: "vi"  # type: ignore[attr-defined]

    sys.modules["kitty"] = kitty_pkg
    sys.modules["kitty.boss"] = kitty_pkg.boss  # type: ignore[attr-defined]
    sys.modules["kitty.key_encoding"] = kitty_pkg.key_encoding  # type: ignore[attr-defined]
    sys.modules["kitty.utils"] = kitty_pkg.utils  # type: ignore[attr-defined]


_make_kitty_stub()

# Now we can safely import search.py
import search as s  # noqa: E402

# ===========================================================================
# SearchEngine tests
# ===========================================================================


class TestSearchEngineBasic(unittest.TestCase):
    """Basic search engine behaviour."""

    LINES = [
        "Hello, World!",
        "foo bar baz",
        "Python is great",
        "hello kitty",
        "FOO BAR",
        "",
        "unicode: café résumé",
    ]

    def _engine(self) -> s.SearchEngine:
        return s.SearchEngine(list(self.LINES))

    # ------------------------------------------------------------------
    # Empty / trivial patterns
    # ------------------------------------------------------------------

    def test_empty_pattern_returns_empty(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.search(""), [])

    def test_no_match_returns_empty(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.search("zzz"), [])

    # ------------------------------------------------------------------
    # Literal mode
    # ------------------------------------------------------------------

    def test_literal_case_insensitive(self) -> None:
        eng = self._engine()
        result = eng.search(
            "hello", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE
        )
        self.assertIn(0, result)  # "Hello, World!"
        self.assertIn(3, result)  # "hello kitty"

    def test_literal_case_sensitive(self) -> None:
        eng = self._engine()
        result = eng.search("Hello", s.SearchMode.LITERAL, s.CaseSensitivity.SENSITIVE)
        self.assertIn(0, result)
        self.assertNotIn(3, result)  # "hello" is lower-case

    def test_literal_escapes_regex_special_chars(self) -> None:
        eng = s.SearchEngine(["price: $9.99", "no match"])
        result = eng.search("$9.99", s.SearchMode.LITERAL)
        self.assertEqual(result, [0])

    def test_literal_dot_not_wildcard(self) -> None:
        eng = s.SearchEngine(["a.b", "axb"])
        result = eng.search("a.b", s.SearchMode.LITERAL)
        self.assertIn(0, result)
        # "axb" should NOT match because "." is escaped in literal mode.
        self.assertNotIn(1, result)

    # ------------------------------------------------------------------
    # Regex mode
    # ------------------------------------------------------------------

    def test_regex_matches(self) -> None:
        eng = self._engine()
        result = eng.search(
            r"\bfoo\b", s.SearchMode.REGEX, s.CaseSensitivity.INSENSITIVE
        )
        self.assertIn(1, result)  # "foo bar baz"
        self.assertIn(4, result)  # "FOO BAR"

    def test_invalid_regex_returns_empty(self) -> None:
        eng = self._engine()
        result = eng.search("[unclosed", s.SearchMode.REGEX)
        self.assertEqual(result, [])

    def test_regex_dot_wildcard(self) -> None:
        eng = s.SearchEngine(["axb", "a.b"])
        result = eng.search("a.b", s.SearchMode.REGEX)
        # Both lines should match in regex mode (dot matches any char).
        self.assertEqual(len(result), 2)

    # ------------------------------------------------------------------
    # Unicode
    # ------------------------------------------------------------------

    def test_unicode_match(self) -> None:
        eng = self._engine()
        result = eng.search("café", s.SearchMode.LITERAL)
        self.assertIn(6, result)

    # ------------------------------------------------------------------
    # Empty lines
    # ------------------------------------------------------------------

    def test_empty_line_not_matched_by_non_empty_pattern(self) -> None:
        eng = self._engine()
        result = eng.search("x", s.SearchMode.LITERAL)
        self.assertNotIn(5, result)  # line 5 is ""

    # ------------------------------------------------------------------
    # Caching
    # ------------------------------------------------------------------

    def test_cache_hit_same_result(self) -> None:
        eng = self._engine()
        r1 = eng.search("hello", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        r2 = eng.search("hello", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        self.assertEqual(r1, r2)

    def test_cache_miss_on_different_pattern(self) -> None:
        eng = self._engine()
        r1 = eng.search("hello")
        r2 = eng.search("world")
        self.assertNotEqual(r1, r2)


class TestSearchEngineNavigation(unittest.TestCase):
    """find_next / find_previous behaviour."""

    MATCH_LINES = [2, 5, 10, 17]

    def _engine(self) -> s.SearchEngine:
        return s.SearchEngine([])

    def test_find_next_advances(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.find_next(self.MATCH_LINES, 0), 1)
        self.assertEqual(eng.find_next(self.MATCH_LINES, 1), 2)

    def test_find_next_wraps(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.find_next(self.MATCH_LINES, 3), 0)

    def test_find_next_no_wrap(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.find_next(self.MATCH_LINES, 3, wrap=False), 3)

    def test_find_previous_goes_back(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.find_previous(self.MATCH_LINES, 2), 1)

    def test_find_previous_wraps(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.find_previous(self.MATCH_LINES, 0), 3)

    def test_find_previous_no_wrap(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.find_previous(self.MATCH_LINES, 0, wrap=False), 0)

    def test_empty_match_lines_unchanged(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.find_next([], 5), 5)
        self.assertEqual(eng.find_previous([], 5), 5)

    def test_initial_minus_one_goes_to_zero(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.find_next(self.MATCH_LINES, -1), 0)


class TestSearchEngineSpans(unittest.TestCase):
    """get_match_spans correctness."""

    def test_single_span(self) -> None:
        eng = s.SearchEngine(["hello world"])
        spans = eng.get_match_spans(
            0, "world", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE
        )
        self.assertEqual(spans, [(6, 11)])

    def test_multiple_spans_on_line(self) -> None:
        eng = s.SearchEngine(["foo foo foo"])
        spans = eng.get_match_spans(
            0, "foo", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE
        )
        self.assertEqual(len(spans), 3)

    def test_out_of_range_line(self) -> None:
        eng = s.SearchEngine(["only one line"])
        self.assertEqual(
            eng.get_match_spans(
                99, "one", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE
            ),
            [],
        )


# ===========================================================================
# SearchState tests
# ===========================================================================


class TestSearchState(unittest.TestCase):
    """Derived properties on SearchState."""

    def test_total_matches(self) -> None:
        st = s.SearchState(match_lines=[1, 2, 3])
        self.assertEqual(st.total_matches, 3)

    def test_counter_text_normal(self) -> None:
        st = s.SearchState(match_lines=[1, 2, 3], current_match_index=1)
        self.assertEqual(st.counter_text, "[2/3]")

    def test_counter_text_empty(self) -> None:
        st = s.SearchState()
        self.assertEqual(st.counter_text, "[0/0]")

    def test_current_line_none_when_no_matches(self) -> None:
        st = s.SearchState(current_match_index=-1, match_lines=[])
        self.assertIsNone(st.current_line)

    def test_current_line_returns_correct_line(self) -> None:
        st = s.SearchState(match_lines=[10, 20, 30], current_match_index=2)
        self.assertEqual(st.current_line, 30)

    def test_mode_flag_literal(self) -> None:
        st = s.SearchState(mode=s.SearchMode.LITERAL)
        self.assertEqual(st.mode_flag, "L")

    def test_mode_flag_regex(self) -> None:
        st = s.SearchState(mode=s.SearchMode.REGEX)
        self.assertEqual(st.mode_flag, "R")

    def test_case_flag_insensitive(self) -> None:
        st = s.SearchState(case=s.CaseSensitivity.INSENSITIVE)
        self.assertEqual(st.case_flag, "I")

    def test_case_flag_sensitive(self) -> None:
        st = s.SearchState(case=s.CaseSensitivity.SENSITIVE)
        self.assertEqual(st.case_flag, "C")


# ===========================================================================
# SearchUI tests
# ===========================================================================


class TestSearchUI(unittest.TestCase):
    """SearchUI rendering sanity checks."""

    def _capture_render(self, state: s.SearchState, cols: int = 80) -> str:
        """Capture what render_search_bar writes to stdout."""
        buf = io.StringIO()
        ui = s.SearchUI(screen_cols=cols, screen_rows=24)
        with patch("sys.stdout", buf):
            ui.render_search_bar(state)
        return buf.getvalue()

    def test_renders_prompt(self) -> None:
        st = s.SearchState(pattern="hello", match_lines=[0], current_match_index=0)
        out = self._capture_render(st)
        self.assertIn("/>", out)

    def test_renders_pattern(self) -> None:
        st = s.SearchState(pattern="hello", match_lines=[0], current_match_index=0)
        out = self._capture_render(st)
        self.assertIn("hello", out)

    def test_renders_counter(self) -> None:
        st = s.SearchState(pattern="x", match_lines=[1, 2, 3], current_match_index=1)
        out = self._capture_render(st)
        self.assertIn("[2/3]", out)

    def test_renders_mode_flag(self) -> None:
        st = s.SearchState(mode=s.SearchMode.REGEX)
        out = self._capture_render(st)
        self.assertIn("R", out)

    def test_pattern_truncated_for_narrow_terminal(self) -> None:
        long_pattern = "a" * 300
        st = s.SearchState(pattern=long_pattern)
        out = self._capture_render(st, cols=40)
        # The ellipsis should appear somewhere in the output.
        self.assertIn("…", out)

    def test_no_match_uses_no_match_colour(self) -> None:
        # When pattern is non-empty and there are no matches the bar should
        # include the red ANSI escape code.
        st = s.SearchState(pattern="zzz", match_lines=[], current_match_index=-1)
        out = self._capture_render(st)
        self.assertIn("196", out)  # 38;5;196 = red


# ===========================================================================
# SearchKitten integration tests
# ===========================================================================


class TestSearchKittenKeyHandling(unittest.TestCase):
    """Test the kitten's key handling logic end-to-end."""

    def _kitten_with_lines(self, lines: List[str]) -> s.SearchKitten:
        kitten = s.SearchKitten(screen_cols=80, screen_rows=24)
        kitten.lines = lines
        kitten.engine = s.SearchEngine(lines)
        # Patch scroll / UI so we don't need a real terminal.
        kitten.scroller.scroll_to = MagicMock()  # type: ignore[method-assign]
        kitten.ui.render_search_bar = MagicMock()  # type: ignore[method-assign]
        kitten.ui.clear_search_bar = MagicMock()  # type: ignore[method-assign]
        kitten.accessor.restore_scroll = MagicMock()  # type: ignore[method-assign]
        return kitten

    def test_typing_updates_pattern(self) -> None:
        k = self._kitten_with_lines(["hello world"])
        k.handle_key("h")
        k.handle_key("i")
        self.assertEqual(k.state.pattern, "hi")

    def test_backspace_deletes_char(self) -> None:
        k = self._kitten_with_lines(["test"])
        k.handle_key("a")
        k.handle_key("b")
        k.handle_key("backspace")
        self.assertEqual(k.state.pattern, "a")

    def test_ctrl_u_clears_pattern(self) -> None:
        k = self._kitten_with_lines(["test"])
        for ch in "hello":
            k.handle_key(ch)
        k.handle_key("ctrl+u")
        self.assertEqual(k.state.pattern, "")

    def test_ctrl_w_deletes_word(self) -> None:
        k = self._kitten_with_lines(["test"])
        for ch in "foo bar":
            k.handle_key(ch)
        k.handle_key("ctrl+w")
        self.assertEqual(k.state.pattern, "foo ")

    def test_tab_toggles_mode(self) -> None:
        k = self._kitten_with_lines(["test"])
        self.assertEqual(k.state.mode, s.SearchMode.LITERAL)
        k.handle_key("tab")
        self.assertEqual(k.state.mode, s.SearchMode.REGEX)
        k.handle_key("tab")
        self.assertEqual(k.state.mode, s.SearchMode.LITERAL)

    def test_ctrl_i_toggles_case(self) -> None:
        k = self._kitten_with_lines(["test"])
        self.assertEqual(k.state.case, s.CaseSensitivity.INSENSITIVE)
        k.handle_key("ctrl+i")
        self.assertEqual(k.state.case, s.CaseSensitivity.SENSITIVE)
        k.handle_key("ctrl+i")
        self.assertEqual(k.state.case, s.CaseSensitivity.INSENSITIVE)

    def test_esc_restores_scroll(self) -> None:
        k = self._kitten_with_lines(["test"])
        k.state.original_scroll_line = 42
        k.handle_key("esc")
        k.accessor.restore_scroll.assert_called_once_with(42)
        self.assertFalse(k.running)

    def test_enter_stops_running(self) -> None:
        k = self._kitten_with_lines(["test"])
        k.handle_key("enter")
        self.assertFalse(k.running)

    def test_search_finds_match_and_scrolls(self) -> None:
        lines = ["no", "hello world", "no"]
        k = self._kitten_with_lines(lines)
        k.handle_key("h")
        k.handle_key("e")
        k.handle_key("l")
        self.assertEqual(k.state.match_lines, [1])
        k.scroller.scroll_to.assert_called()

    def test_navigate_next_advances_index(self) -> None:
        lines = ["foo", "bar", "foo again"]
        k = self._kitten_with_lines(lines)
        for ch in "foo":
            k.handle_key(ch)
        # Should start at index 0.
        self.assertEqual(k.state.current_match_index, 0)
        k.handle_key("ctrl+n")
        self.assertEqual(k.state.current_match_index, 1)

    def test_navigate_previous_wraps(self) -> None:
        lines = ["foo", "bar", "foo again"]
        k = self._kitten_with_lines(lines)
        for ch in "foo":
            k.handle_key(ch)
        # Move to first match then go back — should wrap to last.
        self.assertEqual(k.state.current_match_index, 0)
        k.handle_key("ctrl+p")
        self.assertEqual(k.state.current_match_index, 1)

    def test_max_pattern_length_enforced(self) -> None:
        k = self._kitten_with_lines(["x"])
        for _ in range(s.MAX_PATTERN_LENGTH + 10):
            k.handle_key("a")
        self.assertLessEqual(len(k.state.pattern), s.MAX_PATTERN_LENGTH)

    def test_no_matches_index_is_minus_one(self) -> None:
        k = self._kitten_with_lines(["hello"])
        k.handle_key("z")
        self.assertEqual(k.state.current_match_index, -1)


# ===========================================================================
# _byte_to_key tests
# ===========================================================================


class TestByteToKey(unittest.TestCase):
    """Verify raw byte → key name mappings."""

    def test_ctrl_a(self) -> None:
        self.assertEqual(s._byte_to_key("\x01"), "ctrl+a")

    def test_esc(self) -> None:
        self.assertEqual(s._byte_to_key("\x1b"), "esc")

    def test_enter_lf(self) -> None:
        self.assertEqual(s._byte_to_key("\x0a"), "enter")

    def test_enter_cr(self) -> None:
        self.assertEqual(s._byte_to_key("\x0d"), "enter")

    def test_backspace_del(self) -> None:
        self.assertEqual(s._byte_to_key("\x7f"), "backspace")

    def test_backspace_bs(self) -> None:
        self.assertEqual(s._byte_to_key("\x08"), "backspace")

    def test_tab(self) -> None:
        self.assertEqual(s._byte_to_key("\x09"), "tab")

    def test_printable_passthrough(self) -> None:
        self.assertEqual(s._byte_to_key("a"), "a")
        self.assertEqual(s._byte_to_key("Z"), "Z")
        self.assertEqual(s._byte_to_key("7"), "7")


# ===========================================================================
# Edge case tests
# ===========================================================================


class TestEdgeCases(unittest.TestCase):
    """Edge cases: empty scrollback, wide chars, very long lines."""

    def test_empty_scrollback(self) -> None:
        eng = s.SearchEngine([])
        self.assertEqual(eng.search("anything"), [])

    def test_single_line_scrollback(self) -> None:
        eng = s.SearchEngine(["only line"])
        self.assertEqual(eng.search("only"), [0])

    def test_wide_characters(self) -> None:
        eng = s.SearchEngine(["こんにちは world", "Hello 🌍"])
        r = eng.search("world", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        self.assertIn(0, r)
        r2 = eng.search("🌍", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        self.assertIn(1, r2)

    def test_very_long_line(self) -> None:
        line = "x" * 10_000 + " needle " + "y" * 10_000
        eng = s.SearchEngine([line])
        self.assertEqual(eng.search("needle"), [0])

    def test_many_matches_on_one_line(self) -> None:
        line = "foo " * 1_000
        eng = s.SearchEngine([line])
        spans = eng.get_match_spans(
            0, "foo", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE
        )
        self.assertEqual(len(spans), 1_000)

    def test_pattern_with_newline_in_literal_mode(self) -> None:
        # Newlines in the pattern should not cause a crash.
        eng = s.SearchEngine(["abc\ndef"])
        result = eng.search("abc\ndef", s.SearchMode.LITERAL)
        # The result may or may not match depending on the split; just no crash.
        self.assertIsInstance(result, list)

    def test_kitten_with_empty_lines_stays_runnable(self) -> None:
        k = s.SearchKitten(screen_cols=80, screen_rows=24)
        k.lines = []
        k.engine = s.SearchEngine([])
        k.ui.render_search_bar = MagicMock()  # type: ignore[method-assign]
        k.ui.clear_search_bar = MagicMock()  # type: ignore[method-assign]
        k.accessor.restore_scroll = MagicMock()  # type: ignore[method-assign]
        k.scroller.scroll_to = MagicMock()  # type: ignore[method-assign]
        # Typing should not crash even with no lines.
        k.handle_key("a")
        self.assertEqual(k.state.match_lines, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
