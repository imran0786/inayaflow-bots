#!/usr/bin/env python3
"""BADGE WATCHDOG (13 Dec 2026, board row 606). REPORT ONLY: it never removes a badge.

Imran 13 Dec ~00:00 UTC: "i need the backlink watchdog to update and fix those / i need a automated helper to do this for me and i need the
reports every day", then: "do not remove them" / "wait for their replies until monday and then see what happens".

Daily (06:31 UTC):
  1. Reads the badge list we show on the homepage from genie main: lib/featuredOn.ts (every `href: '...'`) + the plain text links in
     app/components/FeaturedOnRow.tsx (`<a href="https://...">`).
  2. Reads our listing URL(s) on each badge site from the PRIVATE map genie ops-directory-logs ops/badge_listings.json
     ({"<site domain>": {"name": "...", "listings": ["https://..."], "check_after": "YYYY-MM-DD", "note": "..."}}).
  3. Fetches each listing page (GET only, browser user agent, polite gap), reads the rel of every link to inayaflow.ai / viralrocket.ai and
     the robots meta / X-Robots-Tag (same parser as the backlink watchdog).
  4. Per site: FOLLOWED / NOFOLLOW / NOT_LISTED / PENDING (launch date in the future) / BLOCKED (bot wall, could not check) / NO_URL (no
     listing URL in the map yet). Days in a bad state are remembered (ops/badge_watchdog_state.json).
  5. Writes ops/badge_watchdog.md (full table) + ops/badge_watchdog.json (counts, read by the daily robots report email).
No AI, no mail, no sign-in, no form. Public stdout: counts only.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backlink_watchdog"))
import watchdog as wd       # noqa: E402  (reg_domain, observe: the same page reader as the backlink watchdog)

LOGS = os.environ.get("LOGS_DIR", "/tmp/badge_logs")              # checkout of genie ops-directory-logs
OPS = os.path.join(LOGS, "ops")
MAP = os.path.join(OPS, "badge_listings.json")
STATE = os.path.join(OPS, "badge_watchdog_state.json")
REPORT = os.path.join(OPS, "badge_watchdog.md")
JSON_OUT = os.path.join(OPS, "badge_watchdog.json")
GENIE_MAIN_DIR = os.environ.get("GENIE_MAIN_DIR", "/tmp/genie_main_badges")
GENIE_MAIN_REF = os.environ.get("GENIE_MAIN_REF", "HEAD")
DRY = os.environ.get("DRY_RUN", "false").strip().lower() == "true"

BAD = ("NOFOLLOW", "NOT_LISTED")


# ---------- the badge list (genie main source) ----------

def badges_from_source(featured_ts, row_tsx):
    """[{"name", "href", "domain", "kind"}] from lib/featuredOn.ts + FeaturedOnRow.tsx. kind = badge | text."""
    out = []
    for m in re.finditer(r"\{(.*?)\n  \}", featured_ts or "", re.S):
        block = m.group(1)
        h = re.search(r"\bhref:\s*['\"]([^'\"]+)['\"]", block)
        n = re.search(r"\bname:\s*['\"]([^'\"]+)['\"]", block)
        if h:
            out.append({"name": n.group(1) if n else h.group(1), "href": h.group(1), "kind": "badge"})
    for m in re.finditer(r"<a\s+href=\"(https?://[^\"]+)\"[^>]*>([^<]+)</a>", row_tsx or ""):
        out.append({"name": m.group(2).strip(), "href": m.group(1), "kind": "text"})
    for b in out:
        b["domain"] = wd.reg_domain(b["href"])
    return [b for b in out if b["domain"] and not wd.is_ours(b["href"])]


def sites(badges):
    """Badges grouped per site domain (a site with 3 listings is one site): {domain: {"names": [...], "hrefs": [...]}}."""
    out = {}
    for b in badges:
        s = out.setdefault(b["domain"], {"names": [], "hrefs": []})
        if b["name"] not in s["names"]:
            s["names"].append(b["name"])
        s["hrefs"].append(b["href"])
    return out


# ---------- verdict per site ----------

def site_verdict(observations, entry, today):
    """observations: [obs dict per listing URL] (watchdog.observe). -> (status, detail).
    One FOLLOWED listing makes the site FOLLOWED. A launch date in the future (check_after) = PENDING unless already followed."""
    entry = entry or {}
    states = [o.get("state") for o in observations]
    if "FOLLOWED" in states:
        o = observations[states.index("FOLLOWED")]
        return "FOLLOWED", "followed%s" % (" (page has NOINDEX)" if o.get("noindex") else "")
    ca = wd.d(entry.get("check_after"))
    if ca and today < ca:
        return "PENDING", "launch / review date: check from %s" % ca.isoformat()
    if not entry.get("listings"):
        return "NO_URL", "no listing URL in the private map yet"
    if "NOFOLLOW" in states:
        o = observations[states.index("NOFOLLOW")]
        return "NOFOLLOW", "link is %s%s" % (o.get("rel") or "nofollow", " + page NOINDEX" if o.get("noindex") else "")
    if states and all(s in ("BLOCKED", "UNREACHABLE") for s in states):
        return "BLOCKED", "could not check (bot wall or no answer)"
    if "UNSURE" in states:
        o = observations[states.index("UNSURE")]
        return "NOT_LISTED", "page loads but %s" % (o.get("why") or "no link to us in the page code")
    return "NOT_LISTED", "listing page not found (HTTP %s)" % ",".join(str(o.get("http")) for o in observations)


def remember(state, domain, status, today_iso):
    """Days a site has been in a bad state (NOFOLLOW / NOT_LISTED). Back to good = cleared."""
    s = state.setdefault(domain, {})
    if status in BAD:
        if s.get("bad_status") != status:
            s["bad_status"], s["bad_since"] = status, today_iso
    else:
        s.pop("bad_status", None)
        s.pop("bad_since", None)
    s["last"] = status
    return s


def bad_days(s, today):
    since = wd.d((s or {}).get("bad_since"))
    return (today - since).days if since else 0


def build(badge_list, mapping, results, state, today):
    """results: {domain: (status, detail)}. -> (markdown, summary json)."""
    by = sites(badge_list)
    counts = {"sites": len(by), "followed": 0, "nofollow": 0, "not_listed": 0, "pending": 0, "blocked": 0, "unknown_url": 0}
    key = {"FOLLOWED": "followed", "NOFOLLOW": "nofollow", "NOT_LISTED": "not_listed", "PENDING": "pending", "BLOCKED": "blocked",
           "NO_URL": "unknown_url"}
    rows, not_followed = [], []
    order = {"NOFOLLOW": 0, "NOT_LISTED": 1, "NO_URL": 2, "BLOCKED": 3, "PENDING": 4, "FOLLOWED": 5}
    for dom in sorted(by, key=lambda x: (order.get(results.get(x, ("NO_URL",))[0], 9), x)):
        st, detail = results.get(dom, ("NO_URL", "not checked"))
        counts[key[st]] += 1
        name = (mapping.get(dom) or {}).get("name") or by[dom]["names"][0]
        days = bad_days(state.get(dom), today)
        if st in BAD:
            not_followed.append(name)
        note = (mapping.get(dom) or {}).get("note", "")
        rows.append("| %s | %s | %d | %s | %s | %s | %s |" % (
            wd.cell(name, 40), dom, len(by[dom]["hrefs"]), st, wd.cell(detail, 90), ("%d days" % days) if st in BAD else "",
            wd.cell(" ".join((mapping.get(dom) or {}).get("listings", [])[:3]) + ((" / " + note) if note else ""), 160)))
    head = ["# Badge watchdog %s" % today.isoformat(), "",
            "Every badge and text link in the homepage 'As featured on' row (genie main lib/featuredOn.ts + FeaturedOnRow.tsx), checked on "
            "OUR listing page of that site: is the link to us FOLLOWED (rel read in the page code)? REPORT ONLY: nothing is ever removed "
            "by this robot (Imran 13 Dec: \"do not remove them\").", "",
            "Sites %(sites)d: FOLLOWED %(followed)d, NOFOLLOW %(nofollow)d, NOT LISTED %(not_listed)d, PENDING (launch date ahead) %(pending)d, "
            "could not check %(blocked)d, listing URL unknown %(unknown_url)d." % counts, "",
            "| site | domain | badges | status | detail | not followed for | our listing URL(s) / note |", "|---|---|---|---|---|---|---|"]
    md = "\n".join(head + rows) + "\n\nMap of listing URLs (private): genie ops-directory-logs ops/badge_listings.json. A site with " \
         "'listing URL unknown' needs its URL added there by the Director.\n"
    summary = {"date": today.isoformat(), "counts": counts, "not_followed_names": not_followed,
               "unknown_url_names": [(mapping.get(x) or {}).get("name") or by[x]["names"][0] for x in by if results.get(x, ("NO_URL",))[0] == "NO_URL"]}
    return md, summary


# ---------- main ----------

def genie_file(path):
    d = GENIE_MAIN_DIR
    if not os.path.exists(os.path.join(d, ".git")):
        tok = os.environ.get("GENIE_LOGS_TOKEN")
        if not tok:
            return ""
        r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", "--branch", "main",
                            "https://x-access-token:%s@github.com/imran0786/genie.git" % tok, d], capture_output=True, text=True)
        if r.returncode != 0:
            return ""
    r = subprocess.run(["git", "-C", d, "show", "%s:%s" % (GENIE_MAIN_REF, path)], capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""


def main(today=None, observe=None):
    today = today or dt.datetime.now(dt.timezone.utc).date()
    observe = observe or wd.observe
    badge_list = badges_from_source(genie_file("lib/featuredOn.ts"), genie_file("app/components/FeaturedOnRow.tsx"))
    if not badge_list:
        print("badge-watchdog: badge list not readable")
        return 1
    mapping = wd.load_json(MAP, {})
    state = wd.load_json(STATE, {})
    results = {}
    for dom in sites(badge_list):
        entry = mapping.get(dom) or {}
        obs = [observe(u) for u in (entry.get("listings") or [])[:4]]
        results[dom] = site_verdict(obs, entry, today)
        remember(state, dom, results[dom][0], today.isoformat())
    md, summary = build(badge_list, mapping, results, state, today)
    k = summary["counts"]
    print("badge-watchdog: sites=%d followed=%d nofollow=%d not_listed=%d pending=%d blocked=%d unknown_url=%d" % (
        k["sites"], k["followed"], k["nofollow"], k["not_listed"], k["pending"], k["blocked"], k["unknown_url"]))
    if DRY:
        print("badge-watchdog: dry run, nothing saved")
        return 0
    wd.write(REPORT, md)
    wd.write(JSON_OUT, json.dumps(summary, indent=1, ensure_ascii=False, sort_keys=True))
    wd.write(STATE, json.dumps(state, indent=1, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("badge-watchdog: ERROR %s" % type(e).__name__)
        sys.exit(1)
