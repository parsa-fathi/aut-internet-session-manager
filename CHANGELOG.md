# Changelog

## Unreleased

- Reworked the English README for end users and removed repository-creation instructions.
- Updated the Persian README to match the revised installation, configuration, usage, and security guidance.
- Corrected the documented scheduler startup behavior: a new process started after `RUN_AT` runs immediately; previous successes are not persisted across process restarts.
- Clarified the tested/documented platform scope and the limits of the offline test suite.

## 1.0.0 - 2026-11-29

- Added the initial session refresh utility for the AUT internet portal.
- Added scheduled and one-time execution modes, status verification, retry handling, and English logging.
- Added local credentials configuration and repository ignore rules for local secrets and runtime files.
- Added offline unit tests for form parsing, logout-link parsing, URL validation, token redaction, credentials validation, and schedule parsing.
