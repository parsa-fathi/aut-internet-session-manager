# Changelog

## [Unreleased]

## [1.1.0] - 2026-11-30

- Added a Windows desktop interface for account configuration, saved preferences, one-time refresh, daily scheduling, stop control, and live logs.
- Added a one-click Windows launcher that creates a virtual environment and installs dependencies on first launch.
- Added persistent non-secret settings in an ignored local settings file.
- Added operating-system credential storage for remembered passwords through Python Keyring.
- Preserved compatibility with the legacy credentials.json file and the command-line interface.
- Added offline tests for settings validation, password-free settings persistence, and GUI-supplied credentials.
- Updated English and Persian documentation for the desktop workflow and credential handling.

## [1.0.0] - 2026-11-29

- Added the initial session refresh utility for the AUT internet portal.
- Added scheduled and one-time execution modes, status verification, retry handling, and English logging.
- Added local credentials configuration and repository ignore rules for local secrets and runtime files.
- Added offline unit tests for form parsing, logout-link parsing, URL validation, token redaction, credentials validation, and schedule parsing.
