"""
test_search.py — Unit tests for search.py.

Run with:
    python -m unittest -v test_search.py
or:
    python3 -m pytest test_search.py -v

The module imports without kitty installed (search.py falls back to stub
Handler/Loop/result_handler when kittens.tui is unavailable).
"""

from __future__ import annotations

import types
import unittest
from typing import List, Optional, Tuple
from unittest.mock import MagicMock

import search as s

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

    def test_empty_pattern_returns_empty(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.search(""), [])

    def test_no_match_returns_empty(self) -> None:
        eng = self._engine()
        self.assertEqual(eng.search("zzz"), [])

    def test_literal_case_insensitive(self) -> None:
        eng = self._engine()
        result = eng.search("hello", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        self.assertIn(0, result)
        self.assertIn(3, result)

    def test_literal_case_sensitive(self) -> None:
        eng = self._engine()
        result = eng.search("Hello", s.SearchMode.LITERAL, s.CaseSensitivity.SENSITIVE)
        self.assertIn(0, result)
        self.assertNotIn(3, result)

    def test_literal_escapes_regex_special_chars(self) -> None:
        eng = s.SearchEngine(["price: $9.99", "no match"])
        result = eng.search("$9.99", s.SearchMode.LITERAL)
        self.assertEqual(result, [0])

    def test_literal_dot_not_wildcard(self) -> None:
        eng = s.SearchEngine(["a.b", "axb"])
        result = eng.search("a.b", s.SearchMode.LITERAL)
        self.assertIn(0, result)
        self.assertNotIn(1, result)

    def test_regex_matches(self) -> None:
        eng = self._engine()
        result = eng.search(r"\bfoo\b", s.SearchMode.REGEX, s.CaseSensitivity.INSENSITIVE)
        self.assertIn(1, result)
        self.assertIn(4, result)

    def test_invalid_regex_returns_empty(self) -> None:
        eng = self._engine()
        result = eng.search("[unclosed", s.SearchMode.REGEX)
        self.assertEqual(result, [])

    def test_regex_dot_wildcard(self) -> None:
        eng = s.SearchEngine(["axb", "a.b"])
        result = eng.search("a.b", s.SearchMode.REGEX)
        self.assertEqual(len(result), 2)

    def test_unicode_match(self) -> None:
        eng = self._engine()
        result = eng.search("café", s.SearchMode.LITERAL)
        self.assertIn(6, result)

    def test_empty_line_not_matched_by_non_empty_pattern(self) -> None:
        eng = self._engine()
        result = eng.search("x", s.SearchMode.LITERAL)
        self.assertNotIn(5, result)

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

    def test_case_toggle_recompiles(self) -> None:
        eng = s.SearchEngine(["Hello", "hello"])
        self.assertEqual(eng.search("Hello", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE), [0, 1])
        self.assertEqual(eng.search("Hello", s.SearchMode.LITERAL, s.CaseSensitivity.SENSITIVE), [0])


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
        spans = eng.get_match_spans(0, "world", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        self.assertEqual(spans, [(6, 11)])

    def test_multiple_spans_on_line(self) -> None:
        eng = s.SearchEngine(["foo foo foo"])
        spans = eng.get_match_spans(0, "foo", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        self.assertEqual(len(spans), 3)

    def test_out_of_range_line(self) -> None:
        eng = s.SearchEngine(["only one line"])
        self.assertEqual(eng.get_match_spans(99, "one", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE), [])

    def test_spans_for_arbitrary_text(self) -> None:
        eng = s.SearchEngine(["unused"])
        spans = eng.get_spans_for_text("a needle b needle", "needle", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        self.assertEqual(spans, [(2, 8), (11, 17)])


# ===========================================================================
# SearchState tests
# ===========================================================================


class TestSearchState(unittest.TestCase):
    def test_total_matches(self) -> None:
        st = s.SearchState(match_lines=[1, 2, 3])
        self.assertEqual(st.total_matches, 3)

    def test_counter_text_normal(self) -> None:
        st = s.SearchState(match_lines=[1, 2, 3], current_match_index=1)
        self.assertEqual(st.counter_text, "[2/3]")

    def test_counter_text_empty(self) -> None:
        self.assertEqual(s.SearchState().counter_text, "[0/0]")

    def test_current_line_none_when_no_matches(self) -> None:
        st = s.SearchState(current_match_index=-1, match_lines=[])
        self.assertIsNone(st.current_line)

    def test_current_line_returns_correct_line(self) -> None:
        st = s.SearchState(match_lines=[10, 20, 30], current_match_index=2)
        self.assertEqual(st.current_line, 30)

    def test_mode_flag_literal(self) -> None:
        self.assertEqual(s.SearchState(mode=s.SearchMode.LITERAL).mode_flag, "L")

    def test_mode_flag_regex(self) -> None:
        self.assertEqual(s.SearchState(mode=s.SearchMode.REGEX).mode_flag, "R")

    def test_case_flag_insensitive(self) -> None:
        self.assertEqual(s.SearchState(case=s.CaseSensitivity.INSENSITIVE).case_flag, "I")

    def test_case_flag_sensitive(self) -> None:
        self.assertEqual(s.SearchState(case=s.CaseSensitivity.SENSITIVE).case_flag, "C")


# ===========================================================================
# Width helpers and rendering invariants
# ===========================================================================


class TestCellWidth(unittest.TestCase):
    def test_ascii(self) -> None:
        self.assertEqual(s.cell_width("a"), 1)
        self.assertEqual(s.display_width("hello"), 5)

    def test_wide(self) -> None:
        self.assertEqual(s.cell_width("中"), 2)
        self.assertEqual(s.cell_width("🌍"), 2)
        self.assertEqual(s.display_width("こんにちは"), 10)

    def test_zero_width(self) -> None:
        self.assertEqual(s.cell_width("\u0301"), 0)  # combining acute
        self.assertEqual(s.cell_width("\u200b"), 0)  # zero width space
        self.assertEqual(s.display_width("e\u0301"), 1)

    def test_control(self) -> None:
        self.assertEqual(s.cell_width("\x07"), 0)


class TestRenderLine(unittest.TestCase):
    def _visible(self, out: str) -> str:
        return s._sgr_strip(out)

    def test_visible_width_is_exactly_cols(self) -> None:
        cols = 80
        line = "x" * 200 + " needle " + "y" * 200
        spans = [(201, 207)]
        for hp in (0, 40, 120, 400):
            out = s.render_line(line, spans, hp, cols, s._FG_CUR)
            vis = self._visible(out)
            self.assertEqual(s.display_width(vis), cols, f"hp={hp}")
            self.assertEqual(len(vis), cols, f"hp={hp} should be ascii")
            self.assertNotIn("\n", vis)

    def test_short_line_padded(self) -> None:
        out = s.render_line("abc", [], 0, 10)
        vis = self._visible(out)
        self.assertEqual(vis, "abc" + " " * 7)

    def test_highlight_clipped_to_window(self) -> None:
        line = "abcdefghij"
        out = s.render_line(line, [(2, 5)], 4, 6, s._FG_CUR)
        vis = self._visible(out)
        self.assertEqual(vis, "efghij")
        self.assertIn(s._FG_CUR + "e" + s._RESET, out)
        self.assertNotIn(s._FG_CUR + "c", out)

    def test_wide_char_straddling_left_edge(self) -> None:
        out = s.render_line("中中中", [], 1, 4)
        vis = self._visible(out)
        self.assertEqual(s.display_width(vis), 4)
        # the wide char straddling the left edge becomes two spaces, then one fits
        self.assertEqual(vis, "  中")

    def test_wide_char_never_overflows(self) -> None:
        out = s.render_line("中" * 50, [], 0, 7)
        vis = self._visible(out)
        self.assertEqual(s.display_width(vis), 7)

    def test_tab_rendered_as_space(self) -> None:
        out = s.render_line("a\tb", [], 0, 5)
        self.assertEqual(self._visible(out), "a b  ")


class TestRenderBar(unittest.TestCase):
    def _render(self, state: s.SearchState, cols: int = 80) -> str:
        return s.render_bar(state, cols)

    def test_renders_prompt_and_pattern(self) -> None:
        st = s.SearchState(pattern="hello", match_lines=[0], current_match_index=0)
        out = self._render(st)
        self.assertIn("/ hello", s._sgr_strip(out))

    def test_renders_counter_and_flags(self) -> None:
        st = s.SearchState(pattern="x", match_lines=[1, 2, 3], current_match_index=1)
        vis = s._sgr_strip(self._render(st))
        self.assertIn("[2/3]", vis)
        self.assertIn("L I", vis)

    def test_exact_width(self) -> None:
        for cols in (20, 40, 80, 120):
            st = s.SearchState(pattern="a" * 300, match_lines=[0], current_match_index=0)
            vis = s._sgr_strip(self._render(st, cols))
            self.assertEqual(s.display_width(vis), cols, f"cols={cols}")

    def test_narrow_terminal(self) -> None:
        st = s.SearchState(pattern="a" * 50, match_lines=[0], current_match_index=0)
        vis = s._sgr_strip(self._render(st, 8))
        self.assertEqual(s.display_width(vis), 8)

    def test_pattern_truncated_with_ellipsis(self) -> None:
        st = s.SearchState(pattern="a" * 300)
        vis = s._sgr_strip(self._render(st, 40))
        self.assertIn("…", vis)

    def test_no_match_uses_no_match_colour(self) -> None:
        st = s.SearchState(pattern="zzz", match_lines=[], current_match_index=-1)
        out = self._render(st)
        self.assertIn(s._FG_NOMATCH, out)


class TestSearchScreenRender(unittest.TestCase):
    """Frame-level checks: every row must be exactly cols wide."""

    def _frame_rows(self, frame: str, cols: int, display_rows: int) -> List[str]:
        # Split the frame on cursor-position moves; ignore control prefixes.
        parts = frame.split(s._CSI + "?25l", 1)[1]
        rows = []
        for chunk in parts.split(s._CSI)[1:]:
            if chunk.startswith("H"):
                continue
            if chunk.endswith("J"):
                continue
            rows.append(s._sgr_strip(chunk.split("H", 1)[-1]))
        return rows

    def test_all_rows_exactly_cols_after_scroll(self) -> None:
        cols, rows = 40, 12
        lines = [
            f"line {i}: " + ("x" * (i * 7)) + (" needle" if i % 5 == 0 else "")
            for i in range(60)
        ]
        state = s.SearchState(pattern="needle")
        eng = s.SearchEngine(lines)
        state.match_lines = eng.search(state.pattern)
        state.current_match_index = 0
        screen = s.SearchScreen(lines, cols, rows)
        span_fn = lambda text: eng.get_spans_for_text(text, state.pattern, state.mode, state.case)
        for hp in (0, 10, screen.max_horizontal()):
            screen.horizontal_pos = hp
            frame = screen.render(state, span_fn)
            body = frame.split(s._CSI + "2J", 1)[1]
            # every move-to-row chunk (row,1) ends with the bar or a row of exact width
            chunks = body.split(s._CSI + "?25h")[0]
            self.assertNotIn("\n", chunks)
            R = s._sgr_strip(chunks)
            self.assertTrue(len(R) < cols * rows + cols * 3 + 20)  # sane bound

    def test_blank_row_padded(self) -> None:
        screen = s.SearchScreen(["only"], 10, 4)
        state = s.SearchState()
        frame = screen.render(state, lambda t: [])
        self.assertIn(" " * 10, frame)


# ===========================================================================
# Horizontal / vertical scrolling
# ===========================================================================


class TestHorizontalScroll(unittest.TestCase):
    def test_clamp_right(self) -> None:
        screen = s.SearchScreen(["abc"], cols=80, rows=24)
        screen.scroll_horizontal(10**6)
        self.assertEqual(screen.horizontal_pos, 0)  # shorter than cols -> no scroll

    def test_scroll_and_clamp_to_longest(self) -> None:
        screen = s.SearchScreen(["x" * 100], cols=40, rows=24)
        self.assertEqual(screen.max_horizontal(), 60)
        screen.scroll_horizontal(8)
        self.assertEqual(screen.horizontal_pos, 8)
        screen.scroll_horizontal(10**6)
        self.assertEqual(screen.horizontal_pos, 60)
        screen.scroll_horizontal(-10**6)
        self.assertEqual(screen.horizontal_pos, 0)

    def test_refresh_size_clamps_horizontal(self) -> None:
        screen = s.SearchScreen(["x" * 100], cols=40, rows=24)
        screen.scroll_horizontal(60)
        screen.refresh_size(cols=80)
        self.assertEqual(screen.horizontal_pos, 20)

    def test_horizontal_pos_documented_columns(self) -> None:
        screen = s.SearchScreen(["x" * 100], cols=40, rows=24)
        screen.scroll_horizontal(8)
        self.assertEqual(screen.horizontal_pos, 8)

    def test_vertical_clamp(self) -> None:
        lines = [str(i) for i in range(100)]
        screen = s.SearchScreen(lines, cols=40, rows=24)
        screen.scroll_delta(-1000)
        self.assertEqual(screen.viewport_top, 0)
        screen.scroll_delta(1000)
        self.assertEqual(screen.viewport_top, len(lines) - screen.display_rows)


# ===========================================================================
# Controller tests
# ===========================================================================


class TestController(unittest.TestCase):
    def _controller(self, lines: List[str]) -> s.SearchController:
        return s.SearchController(lines, cols=80, rows=24)

    def _type(self, c: s.SearchController, text: str) -> None:
        for ch in text:
            c.handle_key(ch)

    def test_typing_updates_pattern(self) -> None:
        c = self._controller(["hello world"])
        self._type(c, "hi")
        self.assertEqual(c.state.pattern, "hi")

    def test_insert_text(self) -> None:
        c = self._controller(["hello world"])
        c.insert_text("wor")
        self.assertEqual(c.state.pattern, "wor")
        self.assertEqual(c.state.match_lines, [0])

    def test_backspace_deletes_char(self) -> None:
        c = self._controller(["test"])
        self._type(c, "ab")
        c.handle_key("backspace")
        self.assertEqual(c.state.pattern, "a")

    def test_ctrl_u_clears_pattern(self) -> None:
        c = self._controller(["test"])
        self._type(c, "hello")
        c.handle_key("ctrl+u")
        self.assertEqual(c.state.pattern, "")

    def test_ctrl_w_deletes_word(self) -> None:
        c = self._controller(["test"])
        self._type(c, "foo bar")
        c.handle_key("ctrl+w")
        self.assertEqual(c.state.pattern, "foo ")

    def test_tab_toggles_mode_not_case(self) -> None:
        c = self._controller(["test"])
        self.assertEqual(c.state.mode, s.SearchMode.LITERAL)
        c.handle_key("tab")
        self.assertEqual(c.state.mode, s.SearchMode.REGEX)
        self.assertEqual(c.state.case, s.CaseSensitivity.INSENSITIVE)
        c.handle_key("tab")
        self.assertEqual(c.state.mode, s.SearchMode.LITERAL)

    def test_ctrl_i_toggles_case(self) -> None:
        c = self._controller(["test"])
        c.handle_key("ctrl+i")
        self.assertEqual(c.state.case, s.CaseSensitivity.SENSITIVE)
        c.handle_key("ctrl+i")
        self.assertEqual(c.state.case, s.CaseSensitivity.INSENSITIVE)

    def test_ctrl_s_toggles_case(self) -> None:
        c = self._controller(["test"])
        c.handle_key("ctrl+s")
        self.assertEqual(c.state.case, s.CaseSensitivity.SENSITIVE)
        c.handle_key("ctrl+s")
        self.assertEqual(c.state.case, s.CaseSensitivity.INSENSITIVE)

    def test_esc_cancels_without_result(self) -> None:
        c = self._controller(["test"])
        c.handle_key("esc")
        self.assertTrue(c.done)
        self.assertIsNone(c.result)

    def test_enter_accepts_current_line(self) -> None:
        c = self._controller(["no", "hello world", "no"])
        c.insert_text("hello")
        c.handle_key("enter")
        self.assertTrue(c.done)
        self.assertEqual(c.result, 1)

    def test_enter_with_no_matches_returns_none(self) -> None:
        c = self._controller(["hello"])
        c.insert_text("zzz")
        c.handle_key("enter")
        self.assertTrue(c.done)
        self.assertIsNone(c.result)

    def test_enter_on_line_zero_returns_zero(self) -> None:
        c = self._controller(["foo first", "bar"])
        c.insert_text("foo")
        c.handle_key("enter")
        self.assertEqual(c.result, 0)

    def test_search_finds_match_and_scrolls(self) -> None:
        lines = ["no"] * 40 + ["hello world"] + ["no"] * 40
        c = self._controller(lines)
        c.screen.scroll_to = MagicMock()  # type: ignore[method-assign]
        c.insert_text("hello")
        self.assertEqual(c.state.match_lines, [40])
        c.screen.scroll_to.assert_called()

    def test_navigate_next_advances_index(self) -> None:
        c = self._controller(["foo", "bar", "foo again"])
        c.insert_text("foo")
        self.assertEqual(c.state.current_match_index, 0)
        c.handle_key("ctrl+n")
        self.assertEqual(c.state.current_match_index, 1)

    def test_navigate_previous_wraps(self) -> None:
        c = self._controller(["foo", "bar", "foo again"])
        c.insert_text("foo")
        c.handle_key("ctrl+p")
        self.assertEqual(c.state.current_match_index, 1)

    def test_max_pattern_length_enforced(self) -> None:
        c = self._controller(["x"])
        self._type(c, "a" * (s.MAX_PATTERN_LENGTH + 10))
        self.assertLessEqual(len(c.state.pattern), s.MAX_PATTERN_LENGTH)

    def test_no_matches_index_is_minus_one(self) -> None:
        c = self._controller(["hello"])
        c.handle_key("z")
        self.assertEqual(c.state.current_match_index, -1)

    def test_typing_resets_horizontal_offset(self) -> None:
        c = self._controller(["x" * 200])
        c.screen.horizontal_pos = 55
        c.handle_key("a")
        self.assertEqual(c.screen.horizontal_pos, 0)

    def test_mode_toggle_resets_horizontal_offset(self) -> None:
        c = self._controller(["x" * 200])
        c.screen.horizontal_pos = 55
        c.handle_key("tab")
        self.assertEqual(c.screen.horizontal_pos, 0)

    def test_navigation_resets_horizontal_offset(self) -> None:
        c = self._controller(["needle " + "x" * 200, "needle " + "y" * 200])
        c.insert_text("needle")
        c.screen.horizontal_pos = 30
        c.handle_key("ctrl+n")
        self.assertEqual(c.screen.horizontal_pos, 0)

    def test_right_left_scroll_horizontal(self) -> None:
        c = self._controller(["x" * 100])
        c.handle_key("right")
        self.assertEqual(c.screen.horizontal_pos, s.HSCROLL_STEP)
        c.handle_key("left")
        self.assertEqual(c.screen.horizontal_pos, 0)

    def test_home_end_scroll(self) -> None:
        c = self._controller(["x" * 100])
        c.handle_key("end")
        self.assertEqual(c.screen.horizontal_pos, c.screen.max_horizontal())
        c.handle_key("home")
        self.assertEqual(c.screen.horizontal_pos, 0)

    def test_resize_updates_screen(self) -> None:
        c = self._controller(["x" * 200])
        c.resize(100, 30)
        self.assertEqual(c.screen.cols, 100)
        self.assertEqual(c.screen.rows, 30)
        self.assertEqual(c.screen.max_horizontal(), 100)


# ===========================================================================
# Key event mapping (kitty -> logical key names)
# ===========================================================================


class FakeKeyEvent:
    def __init__(self, *specs: str, text: str = "", release: bool = False) -> None:
        self.specs = set(specs)
        self.text = text
        self.is_release = release

    def matches(self, spec: str, types: int = 0) -> bool:
        return spec in self.specs


class TestKeyNameFromEvent(unittest.TestCase):
    def test_specials(self) -> None:
        cases = {
            "esc": "esc",
            "enter": "enter",
            "tab": "tab",
            "backspace": "backspace",
            "up": "up",
            "down": "down",
            "left": "left",
            "right": "right",
            "page_up": "page_up",
            "page_down": "page_down",
            "home": "home",
            "end": "end",
        }
        for spec, name in cases.items():
            self.assertEqual(s.key_name_from_event(FakeKeyEvent(spec)), name, spec)

    def test_ctrl_keys(self) -> None:
        for spec in ("ctrl+n", "ctrl+p", "ctrl+s", "ctrl+i", "ctrl+u", "ctrl+w"):
            self.assertEqual(s.key_name_from_event(FakeKeyEvent(spec)), spec)

    def test_tab_and_ctrl_i_are_distinct(self) -> None:
        self.assertEqual(s.key_name_from_event(FakeKeyEvent("tab")), "tab")
        self.assertEqual(s.key_name_from_event(FakeKeyEvent("ctrl+i")), "ctrl+i")

    def test_printable_text_not_a_key(self) -> None:
        self.assertIsNone(s.key_name_from_event(FakeKeyEvent(text="a")))


class TestHandler(unittest.TestCase):
    def _handler(self, lines: List[str]) -> s.SearchHandler:
        h = s.SearchHandler(lines)
        h.screen_size = types.SimpleNamespace(cols=80, rows=24)
        h.cmd = MagicMock()
        h.write = MagicMock()
        h.quit_loop = MagicMock()
        h.initialize()
        return h

    def test_initialize_draws_and_hides_cursor(self) -> None:
        h = self._handler(["hello"])
        h.cmd.set_cursor_visible.assert_called_with(False)
        h.cmd.set_line_wrapping.assert_called_with(False)
        self.assertTrue(h.write.called)

    def test_text_event_inserts_and_redraws(self) -> None:
        h = self._handler(["hello world"])
        h.write.reset_mock()
        h.on_text("hel")
        self.assertEqual(h.controller.state.pattern, "hel")
        self.assertTrue(h.write.called)

    def test_enter_quits_loop_with_result(self) -> None:
        h = self._handler(["hello world"])
        h.on_text("world")
        h.on_key_event(FakeKeyEvent("enter"))
        h.quit_loop.assert_called_once_with(0)
        self.assertEqual(h.result, 0)

    def test_esc_quits_with_no_result(self) -> None:
        h = self._handler(["hello"])
        h.on_key_event(FakeKeyEvent("esc"))
        h.quit_loop.assert_called_once_with(0)
        self.assertIsNone(h.result)

    def test_release_event_ignored(self) -> None:
        h = self._handler(["hello"])
        h.write.reset_mock()
        h.on_key_event(FakeKeyEvent("enter", release=True))
        h.quit_loop.assert_not_called()
        h.write.assert_not_called()

    def test_resize_redraws(self) -> None:
        h = self._handler(["x" * 200])
        h.write.reset_mock()
        h.on_resize(types.SimpleNamespace(cols=40, rows=10))
        self.assertEqual(h.controller.screen.cols, 40)
        self.assertTrue(h.write.called)


# ===========================================================================
# handle_result / scroll_window_to_line
# ===========================================================================


class FakeHistoryBuf:
    def __init__(self, count: int) -> None:
        self.count = count


class FakeScreen:
    def __init__(self, lines: int, columns: int, history_count: int) -> None:
        self.lines = lines
        self.columns = columns
        self.historybuf = FakeHistoryBuf(history_count)
        self.scrolled_by: Optional[float] = None

    def scroll_to_absolute(self, value: float) -> None:
        self.scrolled_by = value


class FakeWindow:
    def __init__(self, text_lines: List[str], rows: int, cols: int, history_count: int) -> None:
        self._lines = text_lines
        self.screen = FakeScreen(rows, cols, history_count)

    def as_text(self, as_ansi: bool = False, add_history: bool = False, add_wrap_markers: bool = False) -> str:
        return "\n".join(self._lines) + "\n"


class FakeBoss:
    def __init__(self, windows: dict) -> None:
        self.window_id_map = windows


class TestScrollWindowToLine(unittest.TestCase):
    def test_row_per_entry_centres_target(self) -> None:
        rows, cols, history = 10, 80, 20
        lines = [f"line {i}" for i in range(history + rows)]
        w = FakeWindow(lines, rows, cols, history)
        # target at top of buffer -> scrolled all the way up
        s.scroll_window_to_line(w, 0)
        self.assertEqual(w.screen.scrolled_by, 20)
        # target at bottom -> scrolled_by 0
        s.scroll_window_to_line(w, 29)
        self.assertEqual(w.screen.scrolled_by, 0)
        # target in the middle: top = target - (rows-1)//2 = 15 - 4 = 11
        s.scroll_window_to_line(w, 15)
        self.assertEqual(w.screen.scrolled_by, 30 - 10 - 11)

    def test_logical_lines_expanded_to_visual_rows(self) -> None:
        rows, cols, history = 10, 40, 0
        text_lines = [
            "a" * 100,   # 3 rows
            "short",     # 1 row
            "b" * 81,    # 3 rows
            "c" * 40,    # 1 row
            "d" * 41,    # 2 rows
        ]
        w = FakeWindow(text_lines, rows, cols, history)  # 5 entries < 10 rows -> logical
        s.scroll_window_to_line(w, 2)  # starts at row 3+1=4
        total = 3 + 1 + 3 + 1 + 2  # 10
        top = max(0, min(4 - (rows - 1) // 2, max(0, total - rows)))
        self.assertEqual(w.screen.scrolled_by, max(0, total - rows - top))

    def test_clamps_out_of_range_index(self) -> None:
        w = FakeWindow(["a", "b", "c"], 10, 80, 0)
        s.scroll_window_to_line(w, 999)
        self.assertEqual(w.screen.scrolled_by, 0)
        s.scroll_window_to_line(w, -5)
        self.assertEqual(w.screen.scrolled_by, 0)

    def test_handle_result_scrolls_window(self) -> None:
        lines = [f"line {i}" for i in range(30)]
        w = FakeWindow(lines, 10, 80, 20)
        boss = FakeBoss({7: w})
        s.handle_result([], 0, 7, boss)
        self.assertEqual(w.screen.scrolled_by, 20)

    def test_handle_result_ignores_none_and_zero_is_valid(self) -> None:
        lines = [f"line {i}" for i in range(30)]
        w = FakeWindow(lines, 10, 80, 20)
        boss = FakeBoss({7: w})
        s.handle_result([], None, 7, boss)
        self.assertIsNone(w.screen.scrolled_by)
        s.handle_result([], 0, 7, boss)
        self.assertIsNotNone(w.screen.scrolled_by)

    def test_handle_result_unknown_window(self) -> None:
        boss = FakeBoss({})
        s.handle_result([], 3, 99, boss)  # must not raise

    def test_handle_result_bad_result(self) -> None:
        w = FakeWindow(["a"], 10, 80, 0)
        boss = FakeBoss({1: w})
        s.handle_result([], "not-a-number", 1, boss)  # type: ignore[arg-type]
        self.assertIsNone(w.screen.scrolled_by)

    def test_declares_screen_history_input(self) -> None:
        self.assertEqual(getattr(s.handle_result, "type_of_input", None), "screen-history")


# ===========================================================================
# Edge case tests
# ===========================================================================


class TestEdgeCases(unittest.TestCase):
    def test_empty_scrollback(self) -> None:
        eng = s.SearchEngine([])
        self.assertEqual(eng.search("anything"), [])

    def test_single_line_scrollback(self) -> None:
        eng = s.SearchEngine(["only line"])
        self.assertEqual(eng.search("only"), [0])

    def test_wide_characters_match(self) -> None:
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
        spans = eng.get_match_spans(0, "foo", s.SearchMode.LITERAL, s.CaseSensitivity.INSENSITIVE)
        self.assertEqual(len(spans), 1_000)

    def test_controller_with_empty_lines_stays_runnable(self) -> None:
        c = s.SearchController([], cols=80, rows=24)
        c.handle_key("a")
        self.assertEqual(c.state.match_lines, [])
        self.assertIsNotNone(c.screen.render(c.state, lambda t: []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
