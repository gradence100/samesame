# Changelog

## [0.1.0] - 2025-06-02

### Added
- Initial release: duplicate file finder by SHA256 content hash
- Recursive directory scanning with smart skip logic
- .gitignore-aware file traversal (opt-out with --no-gitignore)
- --min-size filter to skip small files
- --no-skip-hidden to include dot-files
- Text and JSON output formats
- 20 tests covering all features

### Notes
- Zero external dependencies, pure Python 3.8+ standard library
- pip install . for system-wide samesame command
