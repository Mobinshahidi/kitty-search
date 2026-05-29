# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
This project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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