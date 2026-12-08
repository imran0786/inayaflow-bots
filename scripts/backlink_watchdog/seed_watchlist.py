"""Build / refresh ops/backlink_watchlist.json for the backlink watchdog (run on the Director's PC, not in the cloud).

Usage:  python seed_watchlist.py <BACKLINK_SHEET.csv> <existing or new watchlist.json>
Inputs: docs/seo/BACKLINK_SHEET.csv of the private inayaflow-social repo (rows LIVE + SUBMITTED-WAITING) and the CURATED
facts below (dates, dashboards and promises copied from docs/seo/ACCOUNTS_AND_LISTINGS.md, 8 Dec 2026).
Facts already in the watchlist file win over the sheet (a Director's hand edit is never overwritten); CURATED wins over both
only for the fields it names. Then push the JSON to imran0786/genie, branch ops-directory-logs, ops/backlink_watchlist.json.
"""
import csv, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as w

# Facts from docs/seo/ACCOUNTS_AND_LISTINGS.md (origin/main, read 8 Dec 2026). expected: LIVE / PENDING / SCHEDULED.
CURATED = [
    {"domain": "launchbuck.com", "listing_url": "https://launchbuck.com/p/inayaflow", "target": "/", "expected": "SCHEDULED",
     "expected_rel": "followed", "submitted": "2026-11-26", "live_date": "2026-12-26", "dashboard": "https://launchbuck.com/dashboard",
     "promise_note": "dashboard showed Dofollow, goes live 2026-12-26", "badge": True},
    {"domain": "ftify.com", "target": "/", "expected": "SCHEDULED", "expected_rel": "followed", "submitted": "2026-11-26",
     "live_date": "2027-01-20", "dashboard": "https://ftify.com/dashboard", "support": "dashboard only",
     "promise_note": "badge found, Visit-website link dofollow while badge stays", "badge": True},
    {"domain": "nicklaunches.com", "target": "/tools/tiktok-shadowban-checker", "expected": "PENDING", "expected_rel": "unknown",
     "submitted": "2026-11-26", "dashboard": "https://nicklaunches.com/profile/"},
    {"domain": "nicklaunches.com", "target": "/tools/tiktok-follower-count-checker", "expected": "SCHEDULED", "expected_rel": "unknown",
     "submitted": "2026-11-26", "live_date": "2026-12-20", "dashboard": "https://nicklaunches.com/profile/"},
    {"domain": "nicklaunches.com", "target": "/analyze", "expected": "PENDING", "expected_rel": "unknown", "submitted": "2026-11-27",
     "dashboard": "https://nicklaunches.com/profile/"},
    {"domain": "directree.io", "listing_url": "https://directree.io/tool/inayaflow", "target": "/", "expected": "SCHEDULED",
     "expected_rel": "followed", "submitted": "2026-11-26", "live_date": "2027-01-01", "badge": True,
     "promise_note": "turns do-follow when the listing goes live, about 1 Jan 2027"},
    {"domain": "tinylaunch.com", "target": "/", "expected": "SCHEDULED", "expected_rel": "nofollow", "submitted": "2026-11-17",
     "live_date": "2026-12-21", "notes": "free = followed only if top 3 + badge"},
    {"domain": "listpitch.com", "listing_url": "https://listpitch.com/site/inayaflow-ai", "target": "/", "expected": "LIVE",
     "expected_rel": "followed", "submitted": "2026-11-26", "badge": True},
    {"domain": "lift-off.sh", "listing_url": "https://lift-off.sh/p/inayaflow", "target": "/", "expected": "LIVE",
     "expected_rel": "unknown", "submitted": "2026-11-26", "badge": True, "notes": "free: dofollow only if top 5 daily"},
    {"domain": "launchaf.com", "listing_url": "https://launchaf.com/products/product-1072", "target": "/", "expected": "LIVE",
     "expected_rel": "followed", "submitted": "2026-11-29", "badge": True},
    {"domain": "launchleague.xyz", "listing_url": "https://launchleague.xyz/?product=inayaflow", "target": "/", "expected": "LIVE",
     "expected_rel": "followed"},
    {"domain": "buildvoyage.com", "listing_url": "https://buildvoyage.com/products/inayaflow", "target": "/", "expected": "PENDING",
     "expected_rel": "unknown", "submitted": "2026-11-26"},
    {"domain": "theapptools.com", "listing_url": "https://theapptools.com/ai/inayaflow", "target": "/", "expected": "PENDING",
     "expected_rel": "unknown", "submitted": "2026-11-26", "badge": True},
    {"domain": "aixlist.com", "target": "/", "expected": "PENDING", "expected_rel": "followed", "submitted": "2026-11-26", "badge": True},
    {"domain": "newtools.site", "target": "/tools/tiktok-shadowban-checker", "expected": "PENDING", "expected_rel": "followed",
     "submitted": "2026-11-26", "dashboard": "https://newtools.site/dashboard", "badge": True,
     "promise_note": "free plan = permanent followed link while our badge stays"},
    {"domain": "superlaunch.io", "target": "/", "expected": "PENDING", "expected_rel": "followed", "submitted": "2026-11-26",
     "promise_note": "free plan = permanent dofollow listing"},
    {"domain": "superlaunch.io", "target": "/analyze", "expected": "PENDING", "expected_rel": "followed", "submitted": "2026-11-26"},
    {"domain": "agents.net", "target": "/tools/tiktok-hashtag-generator", "expected": "PENDING", "expected_rel": "followed", "submitted": "2026-11-26"},
    {"domain": "listedai.co", "target": "/", "expected": "PENDING", "expected_rel": "unknown", "submitted": "2026-11-24"},
    {"domain": "best-ai.org", "target": "/tools/tiktok-hashtag-generator", "expected": "PENDING", "expected_rel": "followed",
     "submitted": "2026-11-27", "badge": True, "notes": "free with a backlink"},
    {"domain": "toolpromote.com", "target": "/tools/tiktok-follower-count-checker", "expected": "PENDING", "expected_rel": "unknown",
     "submitted": "2026-11-25"},
    {"domain": "launchitx.com", "target": "/", "expected": "SCHEDULED", "expected_rel": "unknown", "submitted": "2026-11-25",
     "live_date": "2027-03-07"},
    {"domain": "shipgrowth.dev", "target": "/", "expected": "SCHEDULED", "expected_rel": "followed", "submitted": "2026-11-21",
     "live_date": "2027-03-18", "promise_note": "Visit Website link rel dofollow on their listings"},
    {"domain": "awesomeindie.com", "target": "/", "expected": "SCHEDULED", "expected_rel": "followed", "live_date": "2027-03-10"},
    {"domain": "prolaunch.net", "target": "/", "expected": "SCHEDULED", "expected_rel": "nofollow", "submitted": "2026-11-22",
     "live_date": "2027-07-20", "notes": "nofollow unless their badge is verified"},
    {"domain": "noonlaunch.com", "listing_url": "https://noonlaunch.com/product/inayaflow", "target": "/", "expected": "LIVE",
     "expected_rel": "nofollow", "submitted": "2026-11-22"},
    {"domain": "submitmysaas.com", "listing_url": "https://submitmysaas.com/projects/inayaflow", "target": "/", "expected": "SCHEDULED",
     "expected_rel": "followed", "live_date": "2027-01-25", "badge": True},
    {"domain": "whatlaunched.today", "target": "/", "expected": "SCHEDULED", "expected_rel": "unknown", "submitted": "2026-11-18",
     "live_date": "2027-02-28", "notes": "scheduled 'for February' (no exact day known)"},
    {"domain": "trylaunch.ai", "listing_url": "https://trylaunch.ai/launch/inayaflow", "target": "/", "expected": "LIVE",
     "expected_rel": "unknown", "live_date": "2026-11-27"},
    {"domain": "toolaunch.app", "target": "/tools/tiktok-shadowban-checker", "expected": "SCHEDULED", "expected_rel": "nofollow",
     "live_date": "2026-11-28"},
    {"domain": "toollaunches.com", "listing_url": "https://toollaunches.com/tool/inayaflow-free-tiktok-script-generator",
     "target": "/tools/tiktok-script-generator", "expected": "SCHEDULED", "expected_rel": "followed", "live_date": "2027-01-19",
     "promise_note": "their mail: link will be dofollow from the minute it goes live", "badge": True},
    {"domain": "launchsoar.com", "listing_url": "https://launchsoar.com/product/inayaflow", "target": "/", "expected": "PENDING",
     "expected_rel": "unknown", "submitted": "2026-11-26", "badge": True, "notes": "free = manual review + their badge"},
    {"domain": "huntstartup.com", "listing_url": "https://huntstartup.com/startups/inayaflow", "target": "/", "expected": "PENDING",
     "expected_rel": "unknown", "badge": True},
    {"domain": "wayfindio.com", "target": "/", "expected": "PENDING", "expected_rel": "unknown", "submitted": "2026-11-27", "badge": True},
    {"domain": "saasvault.pro", "listing_url": "https://saasvault.pro/p/InayaFlow", "target": "/", "expected": "LIVE",
     "expected_rel": "followed", "badge": True},
    {"domain": "neeed.directory", "listing_url": "https://neeed.directory/products/inayaflow", "target": "/", "expected": "LIVE",
     "expected_rel": "followed", "badge": True, "promise_note": "dofollow while our badge is verified"},
    {"domain": "fazier.com", "listing_url": "https://fazier.com/launches/inayaflow", "target": "/", "expected": "LIVE",
     "expected_rel": "followed", "badge": True},
    {"domain": "semilaunch.com", "listing_url": "https://semilaunch.com/product/inayaflow", "target": "/", "expected": "LIVE",
     "expected_rel": "followed", "badge": True},
    {"domain": "bricklaun.ch", "listing_url": "https://bricklaun.ch/saas/inayaflow", "target": "/", "expected": "LIVE",
     "expected_rel": "followed", "badge": True},
]
DASHBOARD_RE = re.compile(r"/(dashboard|profile|account|edit|settings|admin)(/|$)", re.I)


def sheet_entries(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    if not rows:
        return []
    k = list(rows[0].keys())
    STATUS, DOMAIN, LINKTYPE, TYPE, PAGES, LIVEURL, FIRST, NOTES = k[12], k[1], k[7], k[4], k[13], k[14], k[15], k[18]
    out = []
    for r in rows:
        st = r[STATUS].strip()
        if st not in ("LIVE", "SUBMITTED-WAITING"):
            continue
        dom = w.reg_domain(r[DOMAIN])
        url = r[LIVEURL].strip()
        dash = ""
        if url and w.norm_path(url) == "/" and "?" not in url and dom not in w.OWN:
            url = ""                                   # a bare site root is not our listing page
        if url and DASHBOARD_RE.search(url):
            dash, url = url, ""
        if url and w.reg_domain(url) != dom and not url.startswith("https://" + dom):
            dom = w.reg_domain(url) or dom
        m = re.findall(r"SUBMITTED (\d{4}-\d{2}-\d{2})", r[NOTES])
        lt = r[LINKTYPE].strip().lower()
        pages = [p.strip() for p in r[PAGES].split(",") if p.strip()]
        out.append({"domain": dom, "listing_url": url, "target": pages[0] if len(pages) == 1 else ("/" if not pages else ""),
                    "expected": "LIVE" if st == "LIVE" else "PENDING",
                    "expected_rel": lt if lt in ("followed", "nofollow") else "unknown",
                    "submitted": min(m) if m else "", "live_date": "", "first_live": r[FIRST].strip(), "dashboard": dash,
                    "kind": r[TYPE].strip(), "source": "sheet"})
    return out


def merge(existing, sheet, curated):
    by = {}
    order = []

    def put(e, wins):
        key = e.get("listing_url") or (e["domain"] + "#" + (e.get("target") or "/"))
        same = by.get(key)
        if same is None:
            # a curated row for a domain whose sheet row has no URL/target replaces that bare row
            for k2, v in list(by.items()):
                if v["domain"] == e["domain"] and not v.get("listing_url") and not e.get("listing_url") and v.get("source") == "sheet" \
                        and (v.get("target") in ("", "/") and e.get("target") in ("", "/")):
                    same, key = v, k2
                    break
            if same is None:
                for k2, v in list(by.items()):
                    if e.get("listing_url") and v["domain"] == e["domain"] and not v.get("listing_url") and v.get("source") == "sheet":
                        del by[k2]
                        order.remove(k2)
                        break
        if same is None:
            by[key] = dict(e)
            order.append(key)
        else:
            for f, v in e.items():
                if v in ("", None):
                    continue
                if wins or same.get(f) in ("", None, "unknown"):
                    same[f] = v
    for e in sheet:
        put(e, False)
    for e in curated:
        put(dict(e, source=e.get("source", "accounts md")), True)
    for e in existing:                        # hand edits in the file win
        put(e, True)
    return [by[k] for k in order]


def main():
    csv_path, out = sys.argv[1], sys.argv[2]
    existing = w.load_json(out, {"entries": []}).get("entries", [])
    entries = merge(existing, sheet_entries(csv_path), CURATED)
    for e in entries:
        e["own"] = w.is_own(e["domain"], e.get("listing_url", ""))
    doc = {"about": "Backlink watchdog watch list. Curated facts per listing (dates, support contact, expected rel). "
                    "The robot also adds every site of ops/live_links.md by itself. Edit by hand: fields win over the seed.",
           "fields": {"domain": "site", "listing_url": "our public listing page", "target": "our page it should link to",
                      "expected": "LIVE / PENDING / SCHEDULED", "expected_rel": "followed / nofollow / unknown",
                      "submitted": "YYYY-MM-DD", "live_date": "scheduled go-live date", "support": "e-mail or 'dashboard only' (empty = robot looks on their site)",
                      "dashboard": "where the Director checks by hand", "promise_note": "why we expect followed", "badge": "their badge is on our homepage"},
           "entries": sorted(entries, key=lambda e: (e["domain"], e.get("target") or ""))}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    print("watchlist: entries=%d live=%d pending=%d scheduled=%d own=%d" % (
        len(entries), sum(e["expected"] == "LIVE" for e in entries), sum(e["expected"] == "PENDING" for e in entries),
        sum(e["expected"] == "SCHEDULED" for e in entries), sum(bool(e["own"]) for e in entries)))


if __name__ == "__main__":
    main()
