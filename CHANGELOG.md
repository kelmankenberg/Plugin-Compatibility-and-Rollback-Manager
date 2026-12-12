# Changelog

## 0.2.1

- Bound child-process output during reads, kill over-limit processes, and reject
  oversized output instead of buffering it without a limit.
- Create restore staging directories with private permissions before copying
  snapshots and preserve restricted permissions on the staging directory.

## 0.2.0

- Harden rollback with atomic directory exchange, host validation and a
  reserved safety snapshot slot.
- Show checkout modifications and document installation, privacy and recovery.
- Improve snapshot management, feedback and translations.
- Add a privacy-safe panel preview.

## 0.1.0

- Initial compatibility inventory, on-demand GitHub checks and rollback points.
- Added in-panel help and browser-based issue drafts.
