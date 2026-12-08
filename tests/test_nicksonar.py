#!/usr/bin/env python3
"""Hermetic tests for nicksonar: NO external network.

A local threaded HTTP server (127.0.0.1, ephemeral port) plays the role of
all the "sites": status_code probes, message probes, redirects, POST APIs,
slow endpoints, flaky endpoints, header checks. The test database is a
Sherlock-format data.json pointing at this local server.
"""

import importlib.machinery
import importlib.util
import http.server
import io
import json
import os
import re
import shutil
import socket
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_loader = importlib.machinery.SourceFileLoader(
    "nicksonar_mod", os.path.join(ROOT, "nicksonar"))
_spec = importlib.util.spec_from_loader("nicksonar_mod", _loader)
nicksonar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nicksonar)

ALICE, BOB = "alice", "bob"


# ---------------------------------------------------------------------------
# local "internet"
# ---------------------------------------------------------------------------

class FakeSites(http.server.BaseHTTPRequestHandler):
    """Every scenario the Sherlock errorTypes can produce, on localhost."""

    def log_message(self, *args):  # keep test output clean
        pass

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def route(self, method):
        srv = self.server
        path = self.path.split("?")[0]
        parts = [p for p in path.strip("/").split("/") if p]
        head = parts[0] if parts else ""
        user = parts[1] if len(parts) > 1 else ""
        srv.hits[path] = srv.hits.get(path, 0) + 1

        if head == "sc":            # status_code
            return self.reply(200 if user == ALICE else 404, "profile page")
        if head == "sc204":         # status_code with errorCode 204
            return self.reply(200 if user == ALICE else 204, "profile")
        if head == "msg":           # message
            return self.reply(200, "welcome home" if user == ALICE
                              else "User not found")
        if head == "msglist":       # message, errorMsg as list
            return self.reply(200, "hello" if user == ALICE
                              else "<title>Error something went wrong.</title>")
        if head == "redir":         # response_url: missing user redirects away
            if user == ALICE:
                return self.reply(200, "profile")
            self.send_response(302)
            self.send_header("Location", "/home")
            self.end_headers()
            return
        if head == "home":
            return self.reply(200, "landing")
        if head == "api":           # POST API, Discord style
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            try:
                name = json.loads(body).get("username")
            except ValueError:
                name = None
            taken = '{"taken": true}' if name == ALICE else '{"taken": false}'
            return self.reply(200, taken)
        if head == "slow":          # 1.2s delay: timeout playground
            time.sleep(1.2)
            return self.reply(200 if user == ALICE else 404, "late")
        if head == "flaky":         # first hit wins, later 404
            srv.flaky[user] = srv.flaky.get(user, 0) + 1
            if srv.flaky[user] == 1:
                return self.reply(200 if user == ALICE else 404, "once")
            return self.reply(404, "gone")
        if head == "hdr":           # needs X-Test header AND alice
            if self.headers.get("X-Test") == "yes" and user == ALICE:
                return self.reply(200, "granted")
            return self.reply(403, "denied")
        if head == "big":           # 3 MiB body, needle early
            return self.reply_raw(b"needle" + b"x" * (3 * 1024 * 1024),
                                  "text/plain")
        if head == "n":             # nsfw playground
            return self.reply(200 if user == ALICE else 404, "profile")
        if head == "rx":            # regexCheck playground
            return self.reply(200 if user == ALICE else 404, "profile")
        if head == "@":             # profile page (url, not probe)
            return self.reply(200, "profile page")
        return self.reply(404, "unknown route")

    def reply(self, code, text):
        self.reply_raw(text.encode(), "text/plain", code)

    def reply_raw(self, body, ctype, code=200):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # client (body cap) may hang up early — fine


def setUpModule():
    global BASE, DB_PATH
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeSites)
    server.hits, server.flaky = {}, {}
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    globals()["SERVER"] = server
    BASE = f"http://127.0.0.1:{server.server_address[1]}"

    db = {
        "$schema": "data.schema.json",
        "SC": {"url": f"{BASE}/sc/{{}}", "urlMain": BASE + "/",
               "errorType": "status_code", "username_claimed": ALICE},
        "SC204": {"url": f"{BASE}/sc204/{{}}", "urlMain": BASE + "/",
                  "errorType": "status_code", "errorCode": 204,
                  "username_claimed": ALICE},
        "MSG": {"url": f"{BASE}/msg/{{}}", "urlMain": BASE + "/",
                "errorType": "message", "errorMsg": "User not found",
                "username_claimed": BOB},
        "MSGLIST": {"url": f"{BASE}/msglist/{{}}", "urlMain": BASE + "/",
                    "errorType": "message",
                    "errorMsg": ["<title>Error something went wrong.</title>",
                                 "404 Not Found"],
                    "username_claimed": ALICE},
        "REDIR": {"url": f"{BASE}/redir/{{}}", "urlMain": BASE + "/",
                  "errorType": "response_url", "errorUrl": BASE + "/home",
                  "username_claimed": ALICE},
        "POSTY": {"url": f"{BASE}/@{{}}", "urlProbe": f"{BASE}/api/unique",
                  "urlMain": BASE + "/", "errorType": "message",
                  "errorMsg": '{"taken": false}',
                  "request_method": "POST",
                  "request_payload": {"username": "{}"},
                  "username_claimed": ALICE},
        "SLOW": {"url": f"{BASE}/slow/{{}}", "urlMain": BASE + "/",
                 "errorType": "status_code", "username_claimed": ALICE},
        "FLAKY": {"url": f"{BASE}/flaky/{{}}", "urlMain": BASE + "/",
                  "errorType": "status_code", "username_claimed": ALICE},
        "HDRC": {"url": f"{BASE}/hdr/{{}}", "urlMain": BASE + "/",
                 "errorType": "message", "errorMsg": "denied",
                 "headers": {"X-Test": "yes"},
                 "username_claimed": ALICE},
        "NOHDR": {"url": f"{BASE}/hdr/{{}}", "urlMain": BASE + "/",
                  "errorType": "message", "errorMsg": "denied",
                  "username_claimed": ALICE},
        "BIG": {"url": f"{BASE}/big/{{}}", "urlMain": BASE + "/",
                "errorType": "message", "errorMsg": "needle",
                "username_claimed": ALICE},
        "RGX": {"url": f"{BASE}/rx/{{}}", "urlMain": BASE + "/",
                "errorType": "status_code", "regexCheck": "^[a-z]{4,10}$",
                "username_claimed": ALICE},
        "NSFW": {"url": f"{BASE}/n/{{}}", "urlMain": BASE + "/",
                 "errorType": "status_code", "isNSFW": True,
                 "username_claimed": ALICE},
        "BADTYPE": {"url": f"{BASE}/sc/{{}}", "errorType": "weird",
                    "username_claimed": ALICE},
        "NOURL": {"errorType": "status_code"},
    }
    tmp = tempfile.mkdtemp(prefix="nicksonar-test-")
    globals()["_TMP"] = tmp
    DB_PATH = os.path.join(tmp, "data.json")
    with open(DB_PATH, "w", encoding="utf-8") as fh:
        json.dump(db, fh)


def tearDownModule():
    globals()["SERVER"].shutdown()
    globals()["SERVER"].server_close()
    shutil.rmtree(globals()["_TMP"], ignore_errors=True)


def hits(path):
    return SERVER.hits.get(path, 0)


# ---------------------------------------------------------------------------
# engine: classification (direct check_site calls)
# ---------------------------------------------------------------------------

class Engine(unittest.TestCase):

    def setUp(self):
        SERVER.flaky.clear()  # flaky answers are per-"first request"

    def site(self, name):
        sites, _ = nicksonar.load_db(DB_PATH)
        return sites[name]

    def check(self, name, user, **kw):
        return nicksonar.check_site(name, self.site(name), user,
                                    timeout=kw.pop("timeout", 5),
                                    retries=kw.pop("retries", 0), **kw)

    def test_status_code_found(self):
        r = self.check("SC", ALICE)
        self.assertEqual(r["status"], "found")
        self.assertEqual(r["http_status"], 200)
        self.assertEqual(r["url"], f"{BASE}/sc/{ALICE}")

    def test_status_code_not_found(self):
        r = self.check("SC", BOB)
        self.assertEqual(r["status"], "not_found")
        self.assertEqual(r["http_status"], 404)

    def test_status_code_custom_error_code(self):
        r = self.check("SC204", BOB)
        self.assertEqual(r["status"], "not_found")
        self.assertEqual(r["http_status"], 204)

    def test_message_string(self):
        self.assertEqual(self.check("MSG", ALICE)["status"], "found")
        self.assertEqual(self.check("MSG", BOB)["status"], "not_found")

    def test_message_list(self):
        self.assertEqual(self.check("MSGLIST", ALICE)["status"], "found")
        self.assertEqual(self.check("MSGLIST", BOB)["status"], "not_found")

    def test_response_url_redirect_is_not_found(self):
        self.assertEqual(self.check("REDIR", ALICE)["status"], "found")
        self.assertEqual(self.check("REDIR", BOB)["status"], "not_found")

    def test_post_payload_and_message(self):
        r = self.check("POSTY", ALICE)
        self.assertEqual(r["status"], "found")
        self.assertEqual(r["probe_url"], f"{BASE}/api/unique")
        self.assertEqual(r["url"], f"{BASE}/@{ALICE}")  # url, not probe
        self.assertEqual(self.check("POSTY", BOB)["status"], "not_found")

    def test_post_request_actually_sent(self):
        before = hits("/api/unique")
        self.check("POSTY", ALICE)
        self.assertEqual(hits("/api/unique"), before + 1)

    def test_headers_merged(self):
        self.assertEqual(self.check("HDRC", ALICE)["status"], "found")

    def test_missing_header_is_ambiguous_not_found(self):
        # NOHDR points at the same endpoint but sends no X-Test -> 403
        r = self.check("NOHDR", ALICE)
        self.assertEqual(r["status"], "ambiguous")
        self.assertIn("403", r["error"])

    def test_regex_invalid_skips_request(self):
        before = hits("/rx/User1")
        r = self.check("RGX", "User1")   # uppercase+digit: fails ^[a-z]{4,10}$
        self.assertEqual(r["status"], "invalid")
        self.assertEqual(hits("/rx/User1"), before)  # zero requests

    def test_regex_valid_probes(self):
        r = self.check("RGX", "dave")
        self.assertEqual(r["status"], "not_found")  # dave != alice -> 404
        self.assertEqual(r["http_status"], 404)

    def test_timeout_is_error(self):
        r = self.check("SLOW", ALICE, timeout=0.3)
        self.assertEqual(r["status"], "error")
        self.assertTrue(r["error"])

    def test_slow_site_within_timeout_is_found(self):
        r = self.check("SLOW", ALICE, timeout=5)
        self.assertEqual(r["status"], "found")

    def test_verify_downgrades_flaky_hit(self):
        r = self.check("FLAKY", ALICE, verify=True)
        self.assertEqual(r["status"], "unverified")
        self.assertFalse(r["verified"])

    def test_no_verify_keeps_flaky_hit(self):
        r = self.check("FLAKY", ALICE, verify=False)
        self.assertEqual(r["status"], "found")

    def test_body_capped_big_response(self):
        # 3 MiB body, needle in the first bytes -> classified, no crash
        r = self.check("BIG", ALICE)
        self.assertEqual(r["status"], "not_found")
        self.assertEqual(r["http_status"], 200)

    def test_retries_recover_from_transport_error(self):
        calls = {"n": 0}

        def flaky_http(url, method, headers, data, timeout):
            calls["n"] += 1
            if calls["n"] == 1:
                return None, None, None, "connection reset"
            return 200, "welcome", url, None

        with mock.patch.object(nicksonar, "_http", flaky_http):
            r = nicksonar.check_site("X", {"url": "http://x/{}",
                                           "errorType": "message",
                                           "errorMsg": "nope"},
                                     ALICE, retries=1)
        self.assertEqual(r["status"], "found")
        self.assertEqual(calls["n"], 2)

    def test_persistent_transport_error_is_error(self):
        def dead_http(*a):
            return None, None, None, "dns failure"

        with mock.patch.object(nicksonar, "_http", dead_http):
            r = nicksonar.check_site("X", {"url": "http://x/{}",
                                           "errorType": "status_code"},
                                     ALICE, retries=2)
        self.assertEqual(r["status"], "error")
        self.assertIn("dns", r["error"])


# ---------------------------------------------------------------------------
# payload / url helpers
# ---------------------------------------------------------------------------

class Helpers(unittest.TestCase):

    def test_subst_payload_recursive(self):
        payload = {"query": "u={}", "variables": {"name": "{}"},
                   "list": ["{}", "keep"], "n": 5}
        out = nicksonar.subst_payload(payload, "alice")
        self.assertEqual(out["query"], "u=alice")
        self.assertEqual(out["variables"]["name"], "alice")
        self.assertEqual(out["list"], ["alice", "keep"])
        self.assertEqual(out["n"], 5)

    def test_urls_equal_normalizes(self):
        self.assertTrue(nicksonar.urls_equal("http://a.com/x/",
                                             "https://A.com/x"))
        self.assertFalse(nicksonar.urls_equal("http://a.com/x",
                                              "http://a.com/y"))

    def test_trunc(self):
        self.assertEqual(nicksonar._trunc("abc", 5), "abc")
        self.assertTrue(nicksonar._trunc("abcdef", 4).endswith("…"))

    def test_human_bytes(self):
        self.assertEqual(nicksonar.human_bytes(500), "500 B")
        self.assertIn("KiB", nicksonar.human_bytes(2048))


# ---------------------------------------------------------------------------
# database layer
# ---------------------------------------------------------------------------

class Database(unittest.TestCase):

    def test_load_db_skips_metadata_and_broken(self):
        sites, warnings = nicksonar.load_db(DB_PATH)
        self.assertNotIn("$schema", sites)
        self.assertNotIn("BADTYPE", sites)
        self.assertNotIn("NOURL", sites)
        self.assertEqual(len(sites), 13)
        self.assertEqual(len(warnings), 2)

    def test_sha256_matches_file(self):
        import hashlib
        digest = hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest()
        self.assertEqual(nicksonar.sha256_of(DB_PATH), digest)

    def test_download_db_writes_file(self):
        dest = os.path.join(tempfile.mkdtemp(prefix="ns-"), "data.json")
        self.addCleanup(shutil.rmtree, os.path.dirname(dest),
                        ignore_errors=True)
        fake_db = json.dumps({"A": {"url": "http://a/{}",
                                    "errorType": "status_code"}})

        def fake_http(url, method, headers, data, timeout):
            return 200, fake_db, url, None

        with mock.patch.object(nicksonar, "_http", fake_http):
            nicksonar.download_db(dest, "http://fake/db")
        self.assertTrue(os.path.exists(dest))
        sites, _ = nicksonar.load_db(dest)
        self.assertEqual(len(sites), 1)

    def test_download_db_failure_raises(self):
        def bad_http(url, method, headers, data, timeout):
            return 404, "", url, None

        with mock.patch.object(nicksonar, "_http", bad_http):
            with self.assertRaises(nicksonar.SonarError):
                nicksonar.download_db("/tmp/never/data.json", "http://x")

    def test_default_db_path_respects_xdg(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/xdgtest"}):
            self.assertEqual(nicksonar.default_db_path(),
                             "/tmp/xdgtest/nicksonar/data.json")

    def test_load_db_bad_json_raises(self):
        bad = tempfile.NamedTemporaryFile(suffix=".json", delete=False,
                                          mode="w")
        bad.write("{not json")
        bad.close()
        self.addCleanup(os.unlink, bad.name)
        with self.assertRaises(nicksonar.SonarError):
            nicksonar.load_db(bad.name)


# ---------------------------------------------------------------------------
# CLI (full pipeline against the local server)
# ---------------------------------------------------------------------------

class CLI(unittest.TestCase):

    def setUp(self):
        SERVER.flaky.clear()

    def run_cli(self, *argv, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        argv = ["--db", DB_PATH, "--quiet", "--no-color", *argv]
        with redirect_stdout(out), redirect_stderr(err):
            rc = nicksonar.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_alice_found_exit_zero(self):
        rc, out, _ = self.run_cli(ALICE, "--concurrency", "10")
        self.assertEqual(rc, 0)
        self.assertIn("✓ SC", out)
        self.assertIn("✓ POSTY", out)
        self.assertIn("11 found", out)
        self.assertIn("authorized OSINT research only", out)

    def test_bob_nothing_found_exit_one(self):
        rc, out, _ = self.run_cli(BOB, "--concurrency", "10")
        self.assertEqual(rc, 1)
        self.assertIn("0 found", out)

    def test_found_only_hides_negatives(self):
        rc, out, _ = self.run_cli(BOB, "--found-only")
        self.assertNotIn("✗", out)
        self.assertNotIn("~", out)

    def test_json_is_pure_stdout(self):
        rc, out, _ = self.run_cli(ALICE, "--json", "--concurrency", "10")
        report = json.loads(out)  # must parse directly, no preamble
        self.assertEqual(report["tool"], "nicksonar")
        self.assertEqual(report["database"]["sites"], 13)
        self.assertIn("sha256", report["database"])
        q = report["queries"][0]
        self.assertEqual(q["username"], ALICE)
        self.assertEqual(q["summary"]["found"], 11)
        statuses = {r["site"]: r["status"] for r in q["results"]}
        self.assertEqual(statuses["BIG"], "not_found")
        self.assertEqual(statuses["NOHDR"], "ambiguous")

    def test_json_out_file(self):
        dest = os.path.join(tempfile.mkdtemp(prefix="ns-"), "a.json")
        self.addCleanup(shutil.rmtree, os.path.dirname(dest), True)
        rc, out, err = self.run_cli(ALICE, "--json", "--out", dest,
                                    "--concurrency", "10")
        self.assertEqual(out, "")  # stdout stays empty
        self.assertIn("written", err)
        self.assertEqual(json.load(open(dest))["queries"][0]["username"],
                         ALICE)

    def test_csv_output(self):
        rc, out, _ = self.run_cli(ALICE, "--csv", "--concurrency", "10")
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 14)  # header + 13 sites
        self.assertEqual(lines[0], "username,site,status,url,http_status,error")

    def test_markdown_report(self):
        dest = os.path.join(tempfile.mkdtemp(prefix="ns-"), "dossier.md")
        self.addCleanup(shutil.rmtree, os.path.dirname(dest), True)
        rc, out, err = self.run_cli(ALICE, "--report", dest,
                                    "--concurrency", "10")
        text = open(dest, encoding="utf-8").read()
        self.assertIn(f"username: `{ALICE}`", text)
        self.assertIn("| SC |", text)
        self.assertIn("sha256", text)
        self.assertIn("authorized OSINT", text)

    def test_multiple_usernames(self):
        rc, out, _ = self.run_cli(ALICE, BOB, "--concurrency", "10")
        self.assertEqual(rc, 0)
        self.assertIn(f"▶ {ALICE}", out)
        self.assertIn(f"▶ {BOB}", out)

    def test_site_filter(self):
        SERVER.hits.clear()
        rc, out, _ = self.run_cli(ALICE, "--site", "MSG", "--site", "SC")
        self.assertEqual(rc, 0)
        self.assertEqual(hits(f"/msg/{ALICE}"), 1)
        self.assertEqual(hits(f"/sc/{ALICE}"), 1)
        self.assertEqual(hits(f"/msglist/{ALICE}"), 0)  # untouched

    def test_exclude_nsfw(self):
        SERVER.hits.clear()
        rc, out, _ = self.run_cli(ALICE, "--exclude-nsfw")
        self.assertEqual(hits(f"/n/{ALICE}"), 0)
        # and without the flag the NSFW site is probed
        rc, out, _ = self.run_cli(ALICE, "--site", "NSFW")
        self.assertEqual(hits(f"/n/{ALICE}"), 1)

    def test_selftest_probes_claimed_usernames(self):
        rc, out, _ = self.run_cli("--selftest", "--concurrency", "10")
        # claimed: alice on most sites, bob on MSG (-> not found: db rot),
        # alice on BIG (-> not found: body needle)
        self.assertIn("10 found", out)
        self.assertEqual(rc, 0)

    def test_timeout_via_cli(self):
        rc, out, _ = self.run_cli(ALICE, "--site", "SLOW", "--timeout", "0.3")
        self.assertEqual(rc, 1)  # timeout -> error, nothing found
        self.assertIn("!", out)

    def test_no_args_shows_help(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = nicksonar.main([])
        self.assertEqual(rc, 2)
        self.assertIn("usage", out.getvalue())

    def test_flags_without_username_is_error(self):
        rc, out, err = self.run_cli("--json")
        self.assertEqual(rc, 2)
        self.assertIn("username", err)

    def test_list_sites(self):
        rc, out, _ = self.run_cli("--list-sites")
        self.assertEqual(rc, 0)
        self.assertIn("13 sites", out)

    def test_list_sites_verbose_names(self):
        rc, out, _ = self.run_cli("--list-sites", "--verbose")
        self.assertIn("SC", out)
        self.assertIn("MSG", out)
        self.assertIn("[18+]", out)  # NSFW marker
        self.assertNotIn("BADTYPE", out)

    def test_update_db_with_fake_http(self):
        dest = os.path.join(tempfile.mkdtemp(prefix="ns-"), "db.json")
        self.addCleanup(shutil.rmtree, os.path.dirname(dest), True)
        fake = json.dumps({"A": {"url": "http://a/{}",
                                 "errorType": "status_code"}})

        def fake_http(url, method, headers, data, timeout):
            return 200, fake, url, None

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(nicksonar, "_http", fake_http):
            with redirect_stdout(out), redirect_stderr(err):
                rc = nicksonar.main(["--update-db", "--db", dest])
        self.assertEqual(rc, 0)
        self.assertIn("database updated", out.getvalue())
        self.assertIn("sites: 1", out.getvalue())

    def test_first_run_downloads_db(self):
        xdg = tempfile.mkdtemp(prefix="ns-xdg-")
        self.addCleanup(shutil.rmtree, xdg, True)
        fake = json.dumps({"A": {"url": f"{BASE}/sc/{{}}",
                                 "errorType": "status_code",
                                 "username_claimed": ALICE}})

        def fake_http(url, method, headers, data, timeout):
            return 200, fake, url, None

        env = {"XDG_CONFIG_HOME": xdg}
        out, err = io.StringIO(), io.StringIO()
        argv = ["--quiet", "--no-color", ALICE, "--concurrency", "4"]
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(nicksonar, "_http", fake_http):
            with redirect_stdout(out), redirect_stderr(err):
                rc = nicksonar.main(argv)
        self.assertEqual(rc, 0)
        self.assertIn("downloading", err.getvalue())
        self.assertTrue(os.path.exists(os.path.join(
            xdg, "nicksonar", "data.json")))

    def test_doctor_without_db(self):
        xdg = tempfile.mkdtemp(prefix="ns-xdg-")
        self.addCleanup(shutil.rmtree, xdg, True)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg}):
            with redirect_stdout(out), redirect_stderr(err):
                rc = nicksonar.main(["--doctor"])
        self.assertEqual(rc, 0)
        self.assertIn("not downloaded yet", out.getvalue())

    def test_doctor_with_fresh_db(self):
        xdg = tempfile.mkdtemp(prefix="ns-xdg-")
        self.addCleanup(shutil.rmtree, xdg, True)
        os.makedirs(os.path.join(xdg, "nicksonar"))
        shutil.copy(DB_PATH, os.path.join(xdg, "nicksonar", "data.json"))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg}):
            with redirect_stdout(out), redirect_stderr(err):
                rc = nicksonar.main(["--doctor"])
        self.assertEqual(rc, 0)
        self.assertIn("13 sites", out.getvalue())

    def test_version_flag(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                nicksonar.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(nicksonar.VERSION, out.getvalue())

    def test_render_result_line(self):
        pal = nicksonar.Palette(False)
        line = nicksonar.render_result_line(
            {"status": "found", "site": "SC", "url": f"{BASE}/sc/x",
             "nsfw": False}, pal)
        self.assertIn("SC", line)
        self.assertIn(f"{BASE}/sc/x", line)

    def test_summary_counts(self):
        s = nicksonar.summarize([{"status": "found"},
                                 {"status": "found"},
                                 {"status": "ambiguous"}])
        self.assertEqual(s["found"], 2)
        self.assertEqual(s["ambiguous"], 1)
        self.assertEqual(s["not_found"], 0)


if __name__ == "__main__":
    unittest.main()
