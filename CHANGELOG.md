# Changelog

## 1.0.0 — 2026-12-08

First release.

- **Reuses the Sherlock project's site database** (MIT): auto-download,
  XDG cache, `--update-db`, `NICKSONAR_DB_URL` override, drop-in `--db`
  for any Sherlock-format file. 480+ sites out of the box.
- Engine: concurrent probes (40 threads default), per-site timeouts and
  transport retries, `regexCheck` pre-validation (invalid usernames send
  zero requests), all three errorTypes (`status_code` incl. custom
  `errorCode`, `message` incl. list form, `response_url`), `urlProbe`
  support, POST sites with `request_payload` substitution.
- Honest classification: found / not_found / invalid / **ambiguous** /
  error — HTTP 403/429/5xx are never reported as hits.
- `--verify`: second pass on every hit to fight false positives.
- `--selftest`: probes each site with its `username_claimed` — database
  rot detection.
- Output: live progress, JSON / CSV / Markdown dossier, every report
  stamped with the database sha256.
- `--site` filtering, `--exclude-nsfw`, `--found-only`, `--quiet`.
- Exit codes grep-style: 0 = found, 1 = nothing, 2 = error.
- 49 hermetic tests against a local HTTP server — no external network.
