"""
search.py — incremental scrollback search kitten for kitty.

Runs as an in-process kitten.  kitty feeds the window's scrollback to stdin
(declared through ``type_of_input='screen-history'``) and calls
``handle_result`` with the id of the real window, so accepting a match can
scroll that window to the matched line.

Install (kitty.conf):
    map ctrl+shift+f kitten search.py

Set ``scrollback_lines`` above the default if you want to search deep history.
"""

from __future__ import annotations

import math
import re
import sys
import unicodedata
from enum import Enum, auto
from typing import List, Optional, Tuple

# ---------------------------------------------------------------------------
# kitty kitten API — available only when running inside kitty.
# Outside kitty (unit tests, tooling) the fallbacks keep the module importable.
# ---------------------------------------------------------------------------
try:
    from kittens.tui.handler import Handler, result_handler  # type: ignore[import-not-found]
    from kittens.tui.loop import Loop  # type: ignore[import-not-found]

    _HAVE_TUI = True
except ImportError:
    _HAVE_TUI = False

    class Handler:  # type: ignore[no-redef]
        pass

    def result_handler(type_of_input: Optional[str] = None, **kwargs: object):  # type: ignore[no-redef]
        def decorate(fn):
            fn.type_of_input = type_of_input  # type: ignore[attr-defined]
            return fn

        return decorate

    class Loop:  # type: ignore[no-redef]
        return_code = 0

        def loop(self, handler) -> None:
            raise RuntimeError('kitty kitten API not available')


# ===== CONSTANTS =====

MAX_PATTERN_LENGTH: int = 200
SEARCH_BAR_HEIGHT: int = 1
VSCROLL_STEP: int = 3
HSCROLL_STEP: int = 8

_ESC = "\x1b"
_CSI = _ESC + "["
_RESET = _CSI + "m"
_BG_BAR = _CSI + "48;5;236m"
_FG_BAR = _CSI + "38;5;255m"
_FG_MATCH = _CSI + "48;5;58;38;5;255m"  # olive bg, white fg
_FG_CUR = _CSI + "48;5;220;38;5;16m"  # yellow bg, black fg
_FG_NOMATCH = _CSI + "38;5;196m"  # red fg
_FG_BOLD = _CSI + "1m"
_HIDE_CURSOR = _CSI + "?25l"
_SHOW_CURSOR = _CSI + "?25h"
_SGR_RE = re.compile(r"\x1b\[[0-9;]*m")


# ===== ENUMS =====


class SearchMode(Enum):
    LITERAL = auto()
    REGEX = auto()


class CaseSensitivity(Enum):
    INSENSITIVE = auto()
    SENSITIVE = auto()


# ===== TEXT WIDTH =====

# East Asian wide/fullwidth ranges plus the emoji blocks that terminals draw
# two cells wide.  box drawing, latin, greek etc. stay one cell.
_WIDE_RANGES: Tuple[Tuple[int, int], ...] = (
    (0x1100, 0x115F),
    (0x231A, 0x231B),
    (0x2329, 0x232A),
    (0x2600, 0x27BF),
    (0x2E80, 0x303E),
    (0x3041, 0x33FF),
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xA000, 0xA4CF),
    (0xAC00, 0xD7A3),
    (0xF900, 0xFAFF),
    (0xFE30, 0xFE6F),
    (0xFF00, 0xFF60),
    (0xFFE0, 0xFFE6),
    (0x1F000, 0x1F0FF),
    (0x1F300, 0x1FAFF),
    (0x20000, 0x3FFFD),
)


def cell_width(ch: str) -> int:
    """Number of terminal cells *ch* occupies (0, 1 or 2)."""
    if not ch:
        return 0
    o = ord(ch)
    if o < 32 or 0x7F <= o < 0xA0:
        return 0
    if o == 0x200B:
        return 0
    if 0xFE00 <= o <= 0xFE0F:
        return 0
    if unicodedata.combining(ch) or unicodedata.category(ch) in ("Mn", "Me", "Cf"):
        return 0
    for start, end in _WIDE_RANGES:
        if start <= o <= end:
            return 2
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    return 1


def display_width(text: str) -> int:
    """Display width of *text* in terminal cells."""
    return sum(cell_width(ch) for ch in text)


def _sgr_strip(text: str) -> str:
    return _SGR_RE.sub("", text)


# ===== STATE =====


class SearchState:
    """All mutable search state in one place.

    A plain class rather than a dataclass: kitty's kitten loader execs a
    custom kitten's source with ``__name__ = 'kitten'`` without registering it
    in ``sys.modules``, and Python 3.14's dataclass machinery resolves string
    annotations through ``sys.modules[cls.__module__]`` (AttributeError).
    """

    def __init__(
        self,
        pattern: str = "",
        mode: SearchMode = SearchMode.LITERAL,
        case: CaseSensitivity = CaseSensitivity.INSENSITIVE,
        current_match_index: int = -1,
        match_lines: Optional[List[int]] = None,
    ) -> None:
        self.pattern = pattern
        self.mode = mode
        self.case = case
        self.current_match_index = current_match_index
        self.match_lines: List[int] = list(match_lines) if match_lines else []

    @property
    def total_matches(self) -> int:
        return len(self.match_lines)

    @property
    def current_line(self) -> Optional[int]:
        if self.current_match_index < 0 or not self.match_lines:
            return None
        return self.match_lines[self.current_match_index]

    @property
    def counter_text(self) -> str:
        if not self.match_lines:
            return "[0/0]"
        return f"[{self.current_match_index + 1}/{self.total_matches}]"

    @property
    def mode_flag(self) -> str:
        return "R" if self.mode is SearchMode.REGEX else "L"

    @property
    def case_flag(self) -> str:
        return "C" if self.case is CaseSensitivity.SENSITIVE else "I"


# ===== SEARCH ENGINE =====


class SearchEngine:
    """Pure-Python incremental search with result and pattern caching."""

    def __init__(self, lines: List[str]) -> None:
        self.lines = lines
        self._cache_key: str = ""
        self._cache_flags: int = -1
        self._cache_result: List[int] = []
        self._re_key: Tuple[str, SearchMode, CaseSensitivity] | None = None
        self._re_obj: Optional[re.Pattern[str]] = None

    def search(
        self,
        pattern: str,
        mode: SearchMode = SearchMode.LITERAL,
        case: CaseSensitivity = CaseSensitivity.INSENSITIVE,
    ) -> List[int]:
        if not pattern:
            self._cache_key = ""
            return []
        flags = re.MULTILINE | (
            re.IGNORECASE if case is CaseSensitivity.INSENSITIVE else 0
        )
        key = pattern + "\x00" + mode.name
        if key == self._cache_key and flags == self._cache_flags:
            return list(self._cache_result)
        compiled = self._compiled(pattern, mode, case)
        if compiled is None:
            self._cache_key = key
            self._cache_flags = flags
            self._cache_result = []
            return []
        result = [i for i, ln in enumerate(self.lines) if compiled.search(ln)]
        self._cache_key = key
        self._cache_flags = flags
        self._cache_result = result
        return list(result)

    def find_next(self, match_lines: List[int], idx: int, wrap: bool = True) -> int:
        if not match_lines:
            return idx
        nxt = idx + 1
        if nxt >= len(match_lines):
            nxt = 0 if wrap else len(match_lines) - 1
        return nxt

    def find_previous(self, match_lines: List[int], idx: int, wrap: bool = True) -> int:
        if not match_lines:
            return idx
        prv = idx - 1
        if prv < 0:
            prv = len(match_lines) - 1 if wrap else 0
        return prv

    def get_match_spans(
        self, line_num: int, pattern: str, mode: SearchMode, case: CaseSensitivity
    ) -> List[Tuple[int, int]]:
        if line_num < 0 or line_num >= len(self.lines):
            return []
        compiled = self._compiled(pattern, mode, case)
        if compiled is None:
            return []
        return [(m.start(), m.end()) for m in compiled.finditer(self.lines[line_num])]

    def get_spans_for_text(
        self, text: str, pattern: str, mode: SearchMode, case: CaseSensitivity
    ) -> List[Tuple[int, int]]:
        """Match spans for an arbitrary text using the cached compiled pattern."""
        if not pattern:
            return []
        compiled = self._compiled(pattern, mode, case)
        if compiled is None:
            return []
        return [(m.start(), m.end()) for m in compiled.finditer(text)]

    def _compiled(
        self, pattern: str, mode: SearchMode, case: CaseSensitivity
    ) -> Optional[re.Pattern[str]]:
        key = (pattern, mode, case)
        if key == self._re_key:
            return self._re_obj
        flags = re.MULTILINE | (
            re.IGNORECASE if case is CaseSensitivity.INSENSITIVE else 0
        )
        obj = self._compile(pattern, mode, flags)
        self._re_key = key
        self._re_obj = obj
        return obj

    @staticmethod
    def _compile(
        pattern: str, mode: SearchMode, flags: int
    ) -> Optional[re.Pattern[str]]:
        if mode is SearchMode.LITERAL:
            pattern = re.escape(pattern)
        try:
            return re.compile(pattern, flags)
        except re.error:
            return None

    def invalidate(self) -> None:
        self._cache_key = ""
        self._re_key = None
        self._re_obj = None

    def _invalidate_cache(self) -> None:
        """Compatibility alias used by benchmark.py."""

        self.invalidate()


# ===== RENDERING =====


def _move(row: int, col: int) -> str:
    return f"{_CSI}{row};{col}H"


def render_line(
    text: str,
    spans: List[Tuple[int, int]],
    horizontal_pos: int,
    cols: int,
    highlight: Optional[str] = None,
) -> str:
    """Render one scrollback line clipped to *cols* cells at *horizontal_pos*.

    The result is a string with SGR sequences whose visible width is exactly
    *cols* cells, so it never wraps and never shifts the rows below it.
    """
    out: List[str] = []
    col = 0  # display column of the next character in the full line
    used = 0  # display columns emitted
    span_i = 0
    in_hl = False
    spans = spans or []

    for idx, raw_ch in enumerate(text):
        if raw_ch == "\t":
            ch, w = " ", 1
        else:
            w = cell_width(raw_ch)
            ch = raw_ch
        if w == 0:
            # combining mark or zero-width character: attach it if visible
            if used and col > horizontal_pos:
                out.append(ch)
            continue
        if col + w <= horizontal_pos:
            col += w
            continue
        if col < horizontal_pos < col + w:
            # a wide character straddles the left edge: blank it out
            ch = " " * w
        if used + w > cols:
            break

        is_hl = False
        if highlight is not None:
            while span_i < len(spans) and spans[span_i][1] <= idx:
                span_i += 1
            if span_i < len(spans) and spans[span_i][0] <= idx < spans[span_i][1]:
                is_hl = True
        if is_hl and not in_hl:
            if highlight is not None:
                out.append(highlight)
            in_hl = True
        elif not is_hl and in_hl:
            out.append(_RESET)
            in_hl = False
        out.append(ch)
        col += w
        used += w

    if in_hl:
        out.append(_RESET)
    if used < cols:
        out.append(" " * (cols - used))
    out.append(_RESET)
    return "".join(out)


def _fit_tail(text: str, width: int) -> str:
    """Fit *text* into *width* cells, keeping the tail and prefixing an ellipsis."""
    if width <= 0:
        return ""
    if display_width(text) <= width:
        return text
    if width == 1:
        return "…"
    budget = width - 1
    tail: List[str] = []
    used = 0
    for ch in reversed(text):
        w = cell_width(ch)
        if used + w > budget:
            break
        tail.append(ch)
        used += w
    return "…" + "".join(reversed(tail))


def render_bar(state: SearchState, cols: int) -> str:
    """Render the bottom search bar, exactly *cols* cells wide."""
    cols = max(1, cols)
    prompt = "/ "
    suffix = f"{state.counter_text} {state.mode_flag} {state.case_flag}"
    suffix_w = display_width(suffix)
    prompt_w = display_width(prompt)
    avail = cols - prompt_w - suffix_w
    if avail < 1:
        # extremely narrow terminal: drop the prompt, keep the suffix
        suffix = _fit_tail(suffix, cols)
        return _BG_BAR + _FG_BAR + suffix.ljust(cols) + _RESET
    pat = _fit_tail(state.pattern, avail)
    left = prompt + pat
    used = display_width(left)
    if state.pattern and not state.match_lines:
        suffix_styled = _FG_NOMATCH + suffix + _BG_BAR + _FG_BAR
    else:
        suffix_styled = suffix
    pad = max(0, cols - used - suffix_w)
    return _BG_BAR + _FG_BAR + left + " " * pad + suffix_styled + _RESET


class SearchScreen:
    """Renders the full-screen search UI over the scrollback text."""

    def __init__(self, lines: List[str], cols: int, rows: int) -> None:
        self.lines = lines
        self.cols = max(1, cols)
        self.rows = max(2, rows)
        self.horizontal_pos = 0
        self._longest = max((display_width(ln) for ln in lines), default=0)
        self.viewport_top = max(0, len(lines) - self.display_rows)

    @property
    def display_rows(self) -> int:
        return max(1, self.rows - SEARCH_BAR_HEIGHT)

    def refresh_size(self, cols: Optional[int] = None, rows: Optional[int] = None) -> None:
        """Refresh terminal dimensions and clamp the scroll offsets."""
        if cols is not None:
            self.cols = max(1, cols)
        if rows is not None:
            self.rows = max(2, rows)
        max_top = max(0, len(self.lines) - self.display_rows)
        self.viewport_top = max(0, min(self.viewport_top, max_top))
        self.clamp_horizontal()

    def max_horizontal(self) -> int:
        return max(0, self._longest - self.cols)

    def clamp_horizontal(self) -> None:
        self.horizontal_pos = max(0, min(self.horizontal_pos, self.max_horizontal()))

    # ------------------------------------------------------------------ #
    # Full repaint                                                         #
    # ------------------------------------------------------------------ #

    def render(self, state: SearchState, span_fn) -> str:
        """Return the escape sequence for a full frame.

        *span_fn* is called as ``span_fn(text)`` and returns match spans as
        ``[(start, end), ...]`` for the given line of text.
        """
        out: List[str] = [_CSI + "H" + _CSI + "2J", _HIDE_CURSOR]
        match_set = set(state.match_lines)
        current_ln = state.current_line
        pattern = state.pattern

        for screen_row in range(self.display_rows):
            buf_line = self.viewport_top + screen_row
            out.append(_move(screen_row + 1, 1))
            out.append(_RESET)
            if buf_line >= len(self.lines):
                out.append(" " * self.cols)
                continue

            text = self.lines[buf_line]
            if pattern:
                spans = span_fn(text)
                if buf_line == current_ln:
                    colour = _FG_CUR
                elif buf_line in match_set:
                    colour = _FG_MATCH
                else:
                    colour = None
            else:
                spans = []
                colour = None
            out.append(render_line(text, spans, self.horizontal_pos, self.cols, colour))

        out.append(_move(self.rows, 1))
        out.append(render_bar(state, self.cols))
        out.append(_SHOW_CURSOR)
        return "".join(out)

    # ------------------------------------------------------------------ #
    # Viewport management                                                  #
    # ------------------------------------------------------------------ #

    def scroll_to(self, target_line: int) -> None:
        """Adjust viewport so *target_line* is visible (centred if possible)."""
        display_rows = self.display_rows
        desired_top = target_line - display_rows // 2
        max_top = max(0, len(self.lines) - display_rows)
        self.viewport_top = max(0, min(desired_top, max_top))

    def scroll_delta(self, delta: int) -> None:
        """Scroll the viewport by *delta* lines (positive = down)."""
        max_top = max(0, len(self.lines) - self.display_rows)
        self.viewport_top = max(0, min(self.viewport_top + delta, max_top))

    def scroll_horizontal(self, delta: int) -> None:
        """Scroll the view horizontally by *delta* columns (positive = right)."""
        self.horizontal_pos = max(0, min(self.horizontal_pos + delta, self.max_horizontal()))


# ===== CONTROLLER (no I/O, testable outside kitty) =====


class SearchController:
    """Owns search state and reacts to logical key names."""

    def __init__(
        self,
        lines: Optional[List[str]] = None,
        cols: int = 80,
        rows: int = 24,
        state: Optional[SearchState] = None,
    ) -> None:
        self.lines = list(lines or [])
        self.state = state or SearchState()
        self.engine = SearchEngine(self.lines)
        self.screen = SearchScreen(self.lines, cols, rows)
        self.done = False
        self.result: Optional[int] = None

    # ------------------------------------------------------------------ #
    # Key dispatch                                                         #
    # ------------------------------------------------------------------ #

    def handle_key(self, name: str) -> None:
        """Handle a logical key name such as ``tab``, ``ctrl+s`` or ``a``."""
        if name == "esc":
            self._cancel()
        elif name == "enter":
            self._confirm()
        elif name == "tab":
            self._cycle_mode()
        elif name in ("ctrl+i", "ctrl+s"):
            self._toggle_case()
        elif name == "ctrl+n":
            self._nav_next()
        elif name == "ctrl+p":
            self._nav_prev()
        elif name == "backspace":
            self._backspace()
        elif name == "ctrl+w":
            self._delete_word()
        elif name == "ctrl+u":
            self._clear_pattern()
        elif name == "up":
            self.screen.scroll_delta(-VSCROLL_STEP)
        elif name == "down":
            self.screen.scroll_delta(VSCROLL_STEP)
        elif name == "page_up":
            self.screen.scroll_delta(-self.screen.display_rows)
        elif name == "page_down":
            self.screen.scroll_delta(self.screen.display_rows)
        elif name == "left":
            self.screen.scroll_horizontal(-HSCROLL_STEP)
        elif name == "right":
            self.screen.scroll_horizontal(HSCROLL_STEP)
        elif name == "home":
            self.screen.horizontal_pos = 0
        elif name == "end":
            self.screen.horizontal_pos = self.screen.max_horizontal()
        elif len(name) == 1 and name.isprintable():
            self._insert(name)

    # ------------------------------------------------------------------ #
    # Editing                                                              #
    # ------------------------------------------------------------------ #

    def insert_text(self, text: str) -> None:
        """Insert printable characters from a text input event."""
        for ch in text:
            if ch in ("\r", "\n", "\t"):
                continue
            if not ch.isprintable():
                continue
            self._insert(ch)

    def _insert(self, ch: str) -> None:
        if len(self.state.pattern) >= MAX_PATTERN_LENGTH:
            return
        self.state.pattern += ch
        self.screen.horizontal_pos = 0
        self._run_search(reset=True)

    def _backspace(self) -> None:
        if self.state.pattern:
            self.state.pattern = self.state.pattern[:-1]
            self.screen.horizontal_pos = 0
            self._run_search(reset=True)

    def _delete_word(self) -> None:
        p = self.state.pattern.rstrip()
        idx = p.rfind(" ")
        self.state.pattern = p[: idx + 1] if idx >= 0 else ""
        self.screen.horizontal_pos = 0
        self._run_search(reset=True)

    def _clear_pattern(self) -> None:
        self.state.pattern = ""
        self.screen.horizontal_pos = 0
        self._run_search(reset=True)

    def _cycle_mode(self) -> None:
        self.state.mode = (
            SearchMode.REGEX
            if self.state.mode is SearchMode.LITERAL
            else SearchMode.LITERAL
        )
        self.engine.invalidate()
        self.screen.horizontal_pos = 0
        self._run_search(reset=False)

    def _toggle_case(self) -> None:
        self.state.case = (
            CaseSensitivity.SENSITIVE
            if self.state.case is CaseSensitivity.INSENSITIVE
            else CaseSensitivity.INSENSITIVE
        )
        self.engine.invalidate()
        self.screen.horizontal_pos = 0
        self._run_search(reset=False)

    # ------------------------------------------------------------------ #
    # Navigation                                                           #
    # ------------------------------------------------------------------ #

    def _nav_next(self) -> None:
        idx = self.engine.find_next(
            self.state.match_lines, self.state.current_match_index
        )
        self.state.current_match_index = idx
        self._scroll_to_current()

    def _nav_prev(self) -> None:
        idx = self.engine.find_previous(
            self.state.match_lines, self.state.current_match_index
        )
        self.state.current_match_index = idx
        self._scroll_to_current()

    def _scroll_to_current(self) -> None:
        line = self.state.current_line
        if line is not None:
            self.screen.horizontal_pos = 0
            self.screen.scroll_to(line)

    # ------------------------------------------------------------------ #
    # Lifecycle                                                            #
    # ------------------------------------------------------------------ #

    def _run_search(self, *, reset: bool) -> None:
        prev = self.state.current_line
        self.state.match_lines = self.engine.search(
            self.state.pattern, self.state.mode, self.state.case
        )
        if not self.state.match_lines:
            self.state.current_match_index = -1
            return
        if reset:
            self.state.current_match_index = 0
            self._scroll_to_current()
        else:
            if prev is not None and prev in self.state.match_lines:
                self.state.current_match_index = self.state.match_lines.index(prev)
            else:
                self.state.current_match_index = 0
                self._scroll_to_current()

    def _cancel(self) -> None:
        self.state.current_match_index = -1
        self.result = None
        self.done = True

    def _confirm(self) -> None:
        self.result = self.state.current_line
        self.done = True

    def resize(self, cols: int, rows: int) -> None:
        self.screen.refresh_size(cols, rows)


# ===== KITTY HANDLER =====

# (shortcut spec understood by KeyEvent.matches, logical key name)
_KEY_SPECS: Tuple[Tuple[str, str], ...] = (
    ("ctrl+n", "ctrl+n"),
    ("ctrl+p", "ctrl+p"),
    ("ctrl+s", "ctrl+s"),
    ("ctrl+i", "ctrl+i"),
    ("ctrl+u", "ctrl+u"),
    ("ctrl+w", "ctrl+w"),
    ("esc", "esc"),
    ("enter", "enter"),
    ("tab", "tab"),
    ("backspace", "backspace"),
    ("up", "up"),
    ("down", "down"),
    ("left", "left"),
    ("right", "right"),
    ("page_up", "page_up"),
    ("page_down", "page_down"),
    ("home", "home"),
    ("end", "end"),
)


def key_name_from_event(key_event) -> Optional[str]:
    """Map a kitty KeyEvent to a logical key name, or None if not a key."""
    for spec, name in _KEY_SPECS:
        try:
            if key_event.matches(spec):
                return name
        except Exception:
            continue
    return None


class SearchHandler(Handler):
    """Translates kitty key events into SearchController actions and paints."""

    def __init__(self, lines: List[str]) -> None:
        self.lines = lines
        self.controller: Optional[SearchController] = None

    def initialize(self) -> None:
        size = self.screen_size
        self.controller = SearchController(self.lines, cols=size.cols, rows=size.rows)
        self.cmd.set_cursor_visible(False)
        self.cmd.set_line_wrapping(False)
        self.draw_screen()

    def draw_screen(self) -> None:
        assert self.controller is not None
        self.write(
            self.controller.screen.render(
                self.controller.state, self._spans_for_line
            )
        )

    def _spans_for_line(self, text: str) -> List[Tuple[int, int]]:
        assert self.controller is not None
        st = self.controller.state
        return self.controller.engine.get_spans_for_text(
            text, st.pattern, st.mode, st.case
        )

    def on_text(self, text: str, in_bracketed_paste: bool = False) -> None:
        if self.controller is None:
            return
        self.controller.insert_text(text)
        self.draw_screen()

    def on_key_event(self, key_event, in_bracketed_paste: bool = False) -> None:
        if self.controller is None or getattr(key_event, "is_release", False):
            return
        name = key_name_from_event(key_event)
        if name is None:
            text = getattr(key_event, "text", "")
            if text:
                self.controller.insert_text(text)
                self.draw_screen()
            return
        self.controller.handle_key(name)
        if self.controller.done:
            self.quit_loop(0)
            return
        self.draw_screen()

    def on_key(self, key_event) -> None:
        # Some kitty versions route keys with no text here; keep behaviour aligned.
        self.on_key_event(key_event)

    def on_resize(self, screen_size) -> None:
        self.screen_size = screen_size
        if self.controller is not None:
            self.controller.resize(screen_size.cols, screen_size.rows)
            self.draw_screen()

    def on_interrupt(self) -> None:
        if self.controller is not None:
            self.controller.handle_key("esc")
        self.quit_loop(0)

    @property
    def result(self) -> Optional[int]:
        return self.controller.result if self.controller is not None else None


# ===== KITTY ENTRY POINTS =====


def main(args: List[str]) -> Optional[int]:
    """Kitten entry point.

    kitty feeds the scrollback (logical lines, history included) on stdin
    because ``handle_result`` declares ``type_of_input='screen-history'``.
    Returns the accepted line index, or None when cancelled or empty.
    """
    if not _HAVE_TUI:
        print(
            "search.py must be run by kitty: map ctrl+shift+f kitten search.py",
            file=sys.stderr,
        )
        return None

    raw = sys.stdin.read()
    lines = raw.splitlines()
    if not lines:
        print("No scrollback to search.")
        return None

    loop = Loop()
    handler = SearchHandler(lines)
    loop.loop(handler)
    return handler.result


def scroll_window_to_line(w, line_index: int) -> None:
    """Scroll window *w* so the line at *line_index* is visible and centred.

    ``as_text(add_history=True)`` may return one entry per screen row or one
    entry per logical (unwrapped) line depending on kitty's history buffer and
    wrap state; both cases are detected by comparing the entry count with the
    window's row count, and logical lines are expanded into visual rows.
    """
    screen = w.screen
    rows = int(screen.lines)
    if rows <= 0:
        return
    text_lines = w.as_text(add_history=True).splitlines()
    if not text_lines:
        return
    line_index = max(0, min(int(line_index), len(text_lines) - 1))

    history_rows = int(screen.historybuf.count)
    if len(text_lines) >= history_rows + rows:
        target_row = line_index
        total_rows = len(text_lines)
    else:
        cols = max(1, int(screen.columns))
        target_row = 0
        total_rows = 0
        for i, ln in enumerate(text_lines):
            if i == line_index:
                target_row = total_rows
            total_rows += max(1, math.ceil(display_width(ln) / cols))

    max_top = max(0, total_rows - rows)
    top = max(0, min(target_row - (rows - 1) // 2, max_top))
    scrolled_by = max(0, total_rows - rows - top)
    screen.scroll_to_absolute(scrolled_by)


@result_handler(type_of_input="screen-history")
def handle_result(
    args: List[str],
    result: Optional[int],
    target_window_id: int,
    boss: object,
) -> None:
    """Called by kitty after main() exits.

    If the user accepted a match we scroll the real window to that line.
    """
    if result is None:
        return
    try:
        line_index = int(result)
    except (TypeError, ValueError):
        return
    try:
        w = boss.window_id_map.get(target_window_id)  # type: ignore[attr-defined]
        if w is None:
            return
        scroll_window_to_line(w, line_index)
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(
        "search.py is a kitty kitten. Add to kitty.conf:\n"
        "    map ctrl+shift+f kitten search.py"
    )
