# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
This project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Changed
- Run as an in-process kitten (`map ctrl+shift+f kitten search.py`) with
  `@result_handler(type_of_input='screen-history')`. kitty now feeds the
  scrollback on stdin and calls `handle_result` with the real window id, so
  accepting a match actually scrolls the window.
- Replaced the raw `/dev/tty` loop with `kittens.tui.handler.Handler` and
  `Loop`; key events arrive as `KeyEvent`s, so `Tab` and `Ctrl+i` are
  distinguishable again (issue #3).
- `handle_result` uses `screen.scroll_to_absolute()`; the old call to a
  non-existent `screen.scroll_to()` was silently swallowed.

### Added
- Clipped rendering: every row is measured in terminal cells and drawn at
  exactly the terminal width, so long lines and matching rows no longer wrap
  and corrupt the frame.
- Bounded horizontal scrolling (`Left`/`Right` by 8 columns, `Home`/`End`),
  reset whenever the pattern, mode, case or current match changes.
- Wide-character and combining-mark handling (`cell_width`, `display_width`).
- Logical-to-visual row mapping when jumping to a wrapped line.
- `Ctrl+s` as an alias for toggling case sensitivity.
- `SearchController` separated from the TUI handler for unit testing.
- 105 unit tests including render-width invariants, scroll clamping, key
  mapping and `scroll_to_absolute` arithmetic.

### Fixed
- Empty/whitespace scrollback prints a message instead of an empty UI.
- Typing after scrolling horizontally no longer leaves the view offset.
- `as_text` result of `0` (first line) is now accepted (was treated as falsy).
- `SearchState` is a plain class: Python 3.14's dataclass machinery crashes
  when kitty execs a custom kitten without registering it in `sys.modules`.
- Untracked committed `__pycache__` files.

### Removed
- README claims for features that never existed (smooth scrolling constants,
  `n`/`N` navigation, `ScrollbackAccessor`, `SmoothScroller`, cursor move on
  Ctrl+A/End).

---

## [1.0.0] — 2025-06-01

### Added
- Incremental search: results update after every keystroke.
- Auto-scroll to match: viewport follows navigation with smooth ease-out
  cubic animation (configurable duration and FPS).
- Regex vs Literal toggle (Tab).
- Case sensitivity toggle (Ctrl+I).
- Live match counter `[current/total]` in the search bar.
- Navigation: `n` / `N` (next/previous) with wrap-around.
- Alternative navigation: `Ctrl+N` / `Ctrl+P`.
- Confirm match with Enter (keeps scroll position); cancel with Esc
  (restores original scroll position).
- Pattern editing: Backspace, Ctrl+W (delete word), Ctrl+U (clear),
  Ctrl+A (cursor to start), Ctrl+E (cursor to end).
- Maximum pattern length clamped to 200 characters.
- Graceful handling of empty scrollback, no matches, invalid regex,
  Unicode, emoji, and wide characters.
- Result caching: O(1) re-render on unchanged pattern.
- Full type annotations (passes `mypy --strict`).
- Google-style docstrings on all public symbols.
- 67 unit tests covering search engine, UI rendering, key handling,
  navigation, and edge cases.
- Performance benchmarks (`benchmark.py`).
- Zero external dependencies (standard library + kitty APIs only).