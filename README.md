# nicksonar

**Sonar for nicknames: ping 480+ sites, map where a username exists.**

![python](https://img.shields.io/badge/python-3.9%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)
![deps](https://img.shields.io/badge/dependencies-zero-9cf)
![sites](https://img.shields.io/badge/site%20db-480%2B-orange)

[Русская версия](README.ru.md)

An OSINT username-search tool in the spirit of [Sherlock][sherlock],
[Maigret][maigret] and [Blackbird][blackbird] — built on one principle:
**don't reinvent the wheels that already work.**

- The valuable part of these tools is the **curated site database** — the
  detection rules for hundreds of sites. nicksonar does not rewrite it: it
  **reuses the Sherlock project's `data.json` (MIT)**, auto-downloads it,
  keeps it cached, and even accepts any custom Sherlock-format database via
  `--db` (drop-in compatible).
- The engine around it is rebuilt as **one zero-dependency Python file**,
  with the things the classics are missing:

| | nicksonar |
|---|---|
| honest results | `found / not_found / invalid / ambiguous / error` — a 403, 429 or 5xx is **never** reported as a hit |
| `--verify` | re-checks every hit once — false-positive protection |
| `--selftest` | probes every site with its `username_claimed` — database rot detection |
| reports | JSON / CSV / **Markdown dossier**, each stamped with the database's sha256 (evidence provenance) |
| safety | `--exclude-nsfw` (19 sites are flagged), timeouts, retries, concurrency, `--site` filtering |
| footprint | one file, stdlib only, curl-installable |

> **Ethics.** For authorized OSINT research only: your own accounts, security
> assessments, journalism, or with the subject's consent. It requests only
> public profile pages — the same pages a browser would show you. Don't use
> it to harass or stalk anyone.

## Quick start

```sh
curl -fsSL https://raw.githubusercontent.com/tim4087/nicksonar/main/install.sh | bash
nicksonar <username>
```

The first run downloads the site database (480+ sites, ~100 KiB) to
`~/.config/nicksonar/data.json`. Refresh it any time with `--update-db`.

Requires: python3 ≥ 3.9. No pip packages. Proxies work through the standard
`http_proxy` / `https_proxy` environment variables.

## Usage

```sh
nicksonar alice                        # search, live results as they come
nicksonar alice --found-only           # only the hits
nicksonar alice --verify               # re-check every hit (slower, cleaner)
nicksonar alice --json --out a.json    # machine-readable
nicksonar alice --csv --out a.csv
nicksonar alice --report dossier.md    # Markdown dossier
nicksonar alice --site GitHub --site GitLab   # targeted re-check
nicksonar alice --exclude-nsfw         # skip 18+ sites
nicksonar --selftest                   # check the database itself
nicksonar --update-db                  # refresh the site database
nicksonar --list-sites [--verbose]     # what's in the database
nicksonar --doctor                     # environment check
```

Sample output:

```
nicksonar 1.0.0 — 481 sites (cache db) · timeout 8s · 40 threads
db: /home/you/.config/nicksonar/data.json
for authorized OSINT research only

▶ alice
 ✓ GitHub — https://github.com/alice
 ✓ GitLab — https://gitlab.com/alice
 ~ SomeFlakySite — second check said not_found
 ! RateLimitedSite (HTTP 429)
  9 found · 456 not found · 12 invalid · 4 ambiguous · 0 errors — 21.3s
```

Exit codes: `0` — at least one profile found, `1` — nothing found,
`2` — error (grep-friendly for scripts).

## The site database

- Source: [sherlock-project/sherlock][sherlock] `data.json`, MIT license —
  thanks to that project and its hundreds of contributors.
- Cached at `$XDG_CONFIG_HOME/nicksonar/data.json`
  (default `~/.config/nicksonar/`).
- Override the URL with the `NICKSONAR_DB_URL` environment variable
  (self-hosted mirrors, Maigret-format experiments of your own).
- Any Sherlock-format file works with `--db PATH` — curate your own list and
  nicksonar will run it.

## How detection works

Each database entry declares how its site says "user not found":

- `errorType: status_code` — not found is an HTTP status (200 = hit,
  `errorCode`/404 = miss, anything else = *ambiguous*)
- `errorType: message` — not found is a substring in the body
  (the classic "User not found" page)
- `errorType: response_url` — missing profiles redirect away; we compare
  the final URL with `errorUrl`

Plus: `regexCheck` validates the username format *before* any request
(invalid = zero requests sent), `urlProbe` lets a site be probed at an API
endpoint while reporting the pretty profile URL, and POST-based sites send
their `request_payload` with the username substituted.

## Tests

49 hermetic tests. No external network: every scenario (redirects, POST
APIs, slow endpoints, flaky hits, 3 MiB bodies, timeouts) is served by a
local threaded HTTP server on 127.0.0.1.

```sh
bash tests/run_tests.sh
```

## Credits & license

- Site database: the [Sherlock project][sherlock] (MIT).
- Inspiration: Sherlock, Maigret, Blackbird, Snoop — the whole username
  OSINT family.
- Engine: MIT — see [LICENSE](LICENSE).

[sherlock]: https://github.com/sherlock-project/sherlock
[maigret]: https://github.com/soxoj/maigret
[blackbird]: https://github.com/p1ngul1n0/blackbird
