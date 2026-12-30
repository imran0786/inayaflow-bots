"""BACKLINK WATCHDOG (8 Dec 2026). Daily, cloud, $0 for the checks (plain GET requests, no AI).

Imran, 8 Dec ~22:50 UTC: "i need a watchdog especially for our backlinks who can keep an eye on the already backlinks,
keep messaging them until they are following done, report us if anything has been taken off, suggest us update us
everything about it".

What it does each run (GitHub Actions only; LOGS_DIR = checkout of the PRIVATE repo imran0786/genie, branch ops-directory-logs):
  1. Watch list = ops/backlink_watchlist.json (curated facts: listing URL, target page, expected state/rel, submitted and
     scheduled dates, support contact) + every site in the link checker's daily ops/live_links.md (added automatically).
  2. Opens each listing URL once (browser user agent, polite gap, timeout) and reads the page code: link to inayaflow.ai /
     viralrocket.ai present? rel followed / nofollow / ugc / sponsored? which of our pages? meta robots / X-Robots-Tag noindex?
  3. Alerts vs the last run: LOST, TURNED_NOFOLLOW, NEW_FOLLOWED, SCHEDULED_PASSED, REVIEW_OVERDUE, NOFOLLOW_BUT_PROMISED,
     PAGE_NOINDEX, TARGET_CHANGED.
  4. Badges / swaps: reads our live homepage + /featured, lists every outbound badge/swap link and flags partners that do not
     give us a live followed link (SWAP RULE).
  5. Follow-ups: for sites with an account/listing (watch list only, never cold prospects) and a support e-mail printed on
     the site's own pages, writes a short fixed-template job file for the outbox robot (ops-outbox outbox/pending/):
     max 1 per site per 3 days (15 Dec; was 6), max 3 per site in total (then "needs Director"), max FOLLOWUP_MAX_PER_RUN per run.
     OFF unless WATCHDOG_FOLLOWUPS=1 and DRY_RUN=false. Dashboard-only sites go to a Chrome-job list for the Director.
  5b. (13 Dec) Listing / badge mail asks: reads ops/backlink_actions.md (rows written by the email replier), checks those sites
     FIRST, marks a row DONE with the rel proof once the listing is followed, puts every OPEN ask at the TOP of the Chrome jobs,
     lists asks open > 3 days as "needs Director" in the short section, and never mails a follow-up to a site with an OPEN ask.
  6. Writes ops/backlink_watchdog.md (full report), ops/backlink_watchdog_section.md (short BACKLINKS section that the
     inbox + backlinks report embeds) and ops/backlink_watchdog_state.json (memory; not written on a dry run).
Never: signs up, fills forms, solves CAPTCHAs, pays, sends mail itself. PUBLIC stdout = counts only.
"""
import datetime, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from html.parser import HTMLParser
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import site_host as SH  # noqa: E402  (30 Dec 2026: the one setting for our website's address, data/site.json)

LOGS = os.environ.get("LOGS_DIR", "/tmp/logs")
OPS = os.path.join(LOGS, "ops")
OUTBOX = os.environ.get("OUTBOX_DIR", "")            # checkout of ops-outbox (only needed when follow-ups are on)
WATCHLIST = os.path.join(OPS, "backlink_watchlist.json")
STATE = os.path.join(OPS, "backlink_watchdog_state.json")
REPORT = os.path.join(OPS, "backlink_watchdog.md")
SECTION = os.path.join(OPS, "backlink_watchdog_section.md")
BADGE_MAP = os.path.join(OPS, "badge_listings.json")              # 15 Dec: ONE list of badge sites (shared with the badge watchdog)
ACTIONS = os.path.join(OPS, "backlink_actions.md")                # 13 Dec: listing / badge mail asks (written by the email replier)
ACTION_UPDATES_OUT = os.environ.get("ACTION_UPDATES_OUT", "")     # copy of this run's OPEN -> DONE changes (the workflow re-applies it on a fresh checkout)
DRY = os.environ.get("DRY_RUN", "true").strip().lower() != "false"
FOLLOWUPS_ON = os.environ.get("WATCHDOG_FOLLOWUPS", "0").strip() == "1"     # kill switch: default OFF
REVIEW_DAYS = int(os.environ.get("REVIEW_DAYS", "21"))
SCHEDULE_GRACE_DAYS = int(os.environ.get("SCHEDULE_GRACE_DAYS", "2"))
FOLLOWUP_GAP_DAYS = 3            # 15 Dec (Imran: "chase them properly"): every 3 days, still max 3 per site
FOLLOWUP_MAX_PER_SITE = 3
FOLLOWUP_MAX_PER_RUN = int(os.environ.get("FOLLOWUP_MAX_PER_RUN", "5"))
CONTACT_REFRESH_DAYS = 30
MAX_DISCOVER = int(os.environ.get("MAX_DISCOVER", "25"))   # sites whose support contact is looked up per run (5 GETs each at most)
GAP = float(os.environ.get("REQ_GAP", "1.5"))
TIMEOUT = 20
MAX_CHECKS = int(os.environ.get("MAX_CHECKS", "400"))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
OURS = ("inayaflow.ai", "viralrocket.ai")
HOME_PAGES = SH.moved(("https://inayaflow.ai/", "https://inayaflow.ai/featured"))
# own platforms (RULEBOOK §0): pages we write ourselves are "own posts", never counted as outside backlinks
OWN = {"blogspot.com", "medium.com", "dev.to", "wordpress.com", "notion.site", "gitbook.io", "linkedin.com", "site123.me",
       "rentry.co", "google.com", "wixsite.com", "hashnode.dev", "telegra.ph", "write.as", "codepen.io", "diigo.com",
       "pearltrees.com", "flipboard.com", "about.me", "gravatar.com", "lnk.bio", "neocities.org", "tumblr.com", "substack.com",
       "x.com", "twitter.com", "github.io", "github.com", "my.canva.site", "canva.site", "figshare.com", "zenodo.org",
       "weebly.com", "strikingly.com", "carrd.co", "tiktok.com", "youtube.com", "instagram.com", "facebook.com", "reddit.com",
       "quora.com", "pinterest.com"}
# outbound links on our homepage that are not badges/swaps
NOT_BADGE = {"chatgpt.com", "openai.com", "x.com", "twitter.com", "tiktok.com", "instagram.com", "youtube.com", "facebook.com",
             "linkedin.com", "apple.com", "google.com", "stripe.com", "github.com", "vercel.com", "supabase.co", "viralrocket.ai",
             "inayaflow.ai", "apps.apple.com", "play.google.com"}
SLD = {"co.uk", "org.uk", "com.au", "co.in", "com.br", "co.nz", "co.za"}
BADGE_KIND = "BADGE_NOT_FOLLOWED"   # 15 Dec: their badge is on our homepage, no followed link back, no launch date ahead
FOLLOW_KINDS = ("LOST", "TURNED_NOFOLLOW", "NOFOLLOW_BUT_PROMISED", BADGE_KIND, "SCHEDULED_PASSED", "REVIEW_OVERDUE")
NEW_ONLY = ("TURNED_NOFOLLOW", "NEW_FOLLOWED", "TARGET_CHANGED")   # change alerts: shown on the day they happen
MONEY_RE = re.compile(r"\$|£|€|\bpay|\bpaid\b|\bprice|\bpricing|\bsponsor|\bfee\b|\bfees\b|\bcost|\bpremium|\bupgrade|\bbuy\b|"
                      r"\bpurchase|\binvoice|\bdiscount|\bcoupon|\bplan\b|\bplans\b|\bfast.?track", re.I)
FIRST_PERSON_RE = re.compile(r"\bI\b|\bI'm\b|\bI've\b|\bI'll\b|\bme\b|\bmy\b|\bmine\b|\bmyself\b")
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_last = [0.0]


# ---------- small helpers ----------
def reg_domain(s):
    s = (s or "").strip().lower()
    if not s:
        return ""
    if "//" not in s:
        s = "http://" + s
    h = (urllib.parse.urlparse(s).hostname or "").lower()
    h = re.sub(r"^www\.", "", h)
    p = h.split(".")
    if len(p) <= 2:
        return h
    return ".".join(p[-3:]) if ".".join(p[-2:]) in SLD else ".".join(p[-2:])


def is_own(domain, url=""):
    d = reg_domain(domain or url)
    host = (urllib.parse.urlparse(url).hostname or "").lower() if url else ""
    return d in OWN or host.endswith(".notion.site") or host.endswith(".canva.site") or host.endswith(".github.io")


def is_ours(href):
    try:
        h = (urllib.parse.urlparse(href).hostname or "").lower()
    except Exception:
        return False
    return any(h == o or h.endswith("." + o) for o in OURS)


def norm_path(url_or_path):
    path = urllib.parse.urlparse(url_or_path or "").path or "/"
    return "/" if path.strip("/") == "" else "/" + path.strip("/")


def d(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def load_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def read(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def write(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


def cell(s, n=120):
    s = re.sub(r"\s+", " ", str(s or "")).replace("|", "/").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------- page code ----------
class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []          # (href, rel, has_img)
        self.robots = []         # meta robots / googlebot content
        self._a = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self._a = [a["href"], (a.get("rel") or "").lower(), False]
            self.links.append(self._a)
        elif tag == "img" and self._a is not None:
            self._a[2] = True
        elif tag == "meta" and (a.get("name") or "").lower() in ("robots", "googlebot"):
            self.robots.append((a.get("content") or "").lower())

    def handle_endtag(self, tag):
        if tag == "a":
            self._a = None


def rel_kind(rel):
    toks = set((rel or "").lower().split())
    for k in ("sponsored", "ugc", "nofollow"):
        if k in toks:
            return k
    return "followed"


def best_rel(rels):
    """Strongest of our links on the page: one followed link is enough."""
    if not rels:
        return None
    kinds = [rel_kind(r) for r in rels]
    if "followed" in kinds:
        return "followed"
    for k in ("nofollow", "ugc", "sponsored"):
        if k in kinds:
            return k
    return "nofollow"


def parse_page(html, headers=None, base=""):
    """-> dict(rel, target, noindex, n_links). rel None = no link to us in the page code."""
    p = Page()
    try:
        p.feed(html or "")
    except Exception:
        pass
    ours = [(urllib.parse.urljoin(base, h), r) for h, r, _img in p.links if is_ours(urllib.parse.urljoin(base, h))]
    rel = best_rel([r for _h, r in ours])
    target = ""
    if rel:
        for h, r in ours:
            if rel_kind(r) == rel:
                target = norm_path(h)
                break
    xrt = str((headers or {}).get("X-Robots-Tag", "") or (headers or {}).get("x-robots-tag", "")).lower()
    toks = set()
    for c_ in p.robots + [xrt]:
        toks |= set(t for t in re.split(r"[\s,;:]+", c_) if t)
    noindex = "noindex" in toks or "none" in toks
    page_nofollow = "nofollow" in toks or "none" in toks
    if rel and page_nofollow:
        rel = "nofollow"                      # QA 8 Dec: page-level nofollow / none makes every link on the page nofollow
    # links that go to us through a redirect (/out?url=..., go.php?...): not readable as a direct link
    redirect = any(not is_ours(urllib.parse.urljoin(base, h)) and re.search(r"(inayaflow|viralrocket)\.ai", urllib.parse.unquote(h), re.I)
                   for h, _r, _img in p.links)
    mention = bool(re.search(r"inayaflow|viralrocket", html or "", re.I))
    return {"rel": rel, "target": target, "noindex": noindex, "page_nofollow": page_nofollow, "n_links": len(ours),
            "redirect": redirect, "mention": mention}


def outbound_badges(html, base):
    """Outbound links on our own page (badges / swaps): {partner domain: dict(href, rel, img)}."""
    p = Page()
    try:
        p.feed(html or "")
    except Exception:
        pass
    out = {}
    for h, r, img in p.links:
        full = urllib.parse.urljoin(base, h)
        if not full.startswith("http") or is_ours(full):
            continue
        dom = reg_domain(full)
        if not dom or dom in NOT_BADGE:
            continue
        cur = out.get(dom)
        if cur is None or (rel_kind(r) == "followed" and rel_kind(cur["rel"]) != "followed"):
            out[dom] = {"href": full, "rel": r, "img": img or (cur or {}).get("img", False)}
    return out


# ---------- fetch ----------
def fetch(url):
    """-> (status, body, headers, blocked). Polite gap, timeout, never raises."""
    wait = GAP - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                                               "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = r.read(3_000_000).decode("utf-8", "replace")
            status, hdr = r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        status, hdr = e.code, dict(e.headers or {})
        try:
            body = e.read(300_000).decode("utf-8", "replace")
        except Exception:
            body = ""
    except Exception:
        return 0, "", {}, False
    low = body.lower()
    hs = " ".join("%s:%s" % kv for kv in hdr.items()).lower()
    cf = "cloudflare" in hs or "cf-ray" in hs or "cf-mitigated" in hs
    blocked = (status in (403, 429, 503) and (cf or "just a moment" in low or "captcha" in low)) or \
              (status == 200 and "just a moment" in low[:3000] and "cloudflare" in low[:8000])
    return status, body, hdr, blocked


def observe(url):
    """One listing page -> observation dict(state, rel, target, noindex, http)."""
    if not url:
        return {"state": "NO_URL", "rel": "", "target": "", "noindex": False, "http": 0}
    st, body, hdr, blocked = fetch(url)
    return classify(st, body, hdr, blocked, url)


def classify(status, body, headers, blocked, url=""):
    if blocked:
        return {"state": "BLOCKED", "rel": "", "target": "", "noindex": False, "http": status}
    if status == 0 or status >= 500:
        return {"state": "UNREACHABLE", "rel": "", "target": "", "noindex": False, "http": status}
    if status in (404, 410):
        return {"state": "NOT_FOUND", "rel": "", "target": "", "noindex": False, "http": status}
    if status != 200:
        return {"state": "UNREACHABLE", "rel": "", "target": "", "noindex": False, "http": status}
    p = parse_page(body, headers, url)
    if not p["rel"]:
        why = ("link goes through a redirect" if p["redirect"] else
               "page names InayaFlow but has no direct link (maybe added by JavaScript)" if p["mention"] else "no link to us in the page code")
        return {"state": "UNSURE", "rel": "", "target": "", "noindex": p["noindex"], "http": status, "why": why}
    return {"state": "FOLLOWED" if p["rel"] == "followed" else "NOFOLLOW", "rel": p["rel"], "target": p["target"],
            "noindex": p["noindex"], "http": status}


# ---------- watch list ----------
def entry_key(e):
    return e.get("listing_url") or (e["domain"] + "#" + (e.get("target") or "/"))


def parse_live_links(text):
    """Link checker rows: site | status | link rel | listing URL | first seen | last checked | our page."""
    rows = []
    for line in (text or "").splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) >= 6 and c[0] not in ("site", "---") and not c[0].startswith(("-", "#")) and "." in c[0]:
            rows.append({"site": c[0], "status": c[1], "rel": c[2], "url": c[3], "first": c[4], "page": c[6] if len(c) > 6 else ""})
    return rows


def build_watch(watchlist, live_rows):
    """Curated entries + every link-checker site that is not on the list yet. Link checker URLs fill missing listing URLs."""
    entries, by_domain = [], {}
    for e in watchlist.get("entries", []) if isinstance(watchlist, dict) else []:
        if not isinstance(e, dict) or not e.get("domain"):
            continue
        e = dict(e)
        e["domain"] = reg_domain(e["domain"]) or e["domain"]
        e.setdefault("source", "watchlist")
        entries.append(e)
        by_domain.setdefault(e["domain"], []).append(e)
    for r in live_rows:
        url = r["url"] if r["url"].startswith("http") else ""
        dom = reg_domain(url) if url else reg_domain(r["site"])
        if dom in OURS or not dom:
            continue
        mine = by_domain.get(dom, [])
        if url and any(norm_url(x.get("listing_url")) == norm_url(url) for x in mine):
            continue
        no_url = [x for x in mine if not x.get("listing_url")]
        if url and no_url:
            no_url[0]["listing_url"] = url            # the link checker found the page we were waiting for
            no_url[0]["url_from"] = "link checker"
            continue
        if mine and not url:
            continue
        exp = "LIVE" if r["status"] in ("LIVE", "GONE") else "PENDING"
        rel = r["rel"] if r["rel"] in ("followed", "nofollow", "ugc", "sponsored") else "unknown"
        e = {"domain": dom, "listing_url": url, "target": r.get("page") or "", "expected": exp, "expected_rel": rel,
             "submitted": "", "live_date": "", "support": "", "source": "link checker", "first_live": r.get("first", "")}
        entries.append(e)
        by_domain.setdefault(dom, []).append(e)
    for e in entries:
        e["own"] = bool(e.get("own")) or is_own(e["domain"], e.get("listing_url", ""))
    return entries


def norm_url(u):
    return re.sub(r"^https?://(www\.)?", "", (u or "").strip().lower()).rstrip("/")


# ---------- badge sites: ONE list (15 Dec 2026) ----------
def badge_sites(bmap):
    """ops/badge_listings.json -> {registered domain: facts}. Facts: listings [urls], check_after (day after the launch date),
    needs_us (the next step is OURS: text of the Chrome job), chrome_check (robot cannot read the page), support (e-mail),
    chrome_followed (date of the last Chrome read that showed a followed link), chased [dates of chase mails sent by hand], chase (true = we are NOT listed, whatever the page code looks like: chase by mail),
    hold (text: never chase, e.g. settled by hand)."""
    out = {}
    for k, v in (bmap or {}).items() if isinstance(bmap, dict) else []:
        dom = reg_domain(k)
        if dom and not str(k).startswith("_") and isinstance(v, dict):
            out[dom] = v
    return out


def add_badge_entries(entries, bsites):
    """Every listing page of the badge list is watched (no second list, no false alarm from a missing / wrong address).
    A badge site with no listing page at all still gets one row, so it can be chased."""
    by_dom = {}
    for e in entries:
        by_dom.setdefault(e["domain"], []).append(e)
    for dom in sorted(bsites):
        b, mine = bsites[dom], by_dom.setdefault(dom, [])
        have = {norm_url(x.get("listing_url")) for x in mine if x.get("listing_url")}
        urls = [u for u in (b.get("listings") or []) if isinstance(u, str) and u.startswith("http") and norm_url(u) not in have]
        for u in urls or ([""] if not mine else []):
            e = {"domain": dom, "listing_url": u, "target": "/", "expected": "PENDING", "expected_rel": "followed", "submitted": "",
                 "live_date": str(b.get("check_after") or ""), "support": "", "source": "badge list", "own": False}
            entries.append(e)
            mine.append(e)
        for e in mine:
            e["badge"] = True
            if EMAIL_RE.fullmatch(str(b.get("support") or "")) and not e.get("support"):
                e["support"] = b["support"]
    return entries


def badge_status(best, b, today, n_chased, open_ask):
    """One badge site -> FOLLOWED | WAIT_LAUNCH | NEEDS_US | UNCHECKED | CHASE | NO_ANSWER (pure).
    best = best observation over the site's listings (with "entry"), or None when no listing is watched."""
    b = b or {}
    st = (best or {}).get("state")
    if st == "FOLLOWED":
        return "FOLLOWED"
    seen = d(b.get("chrome_followed"))                     # a Chrome read (page built by script): good for 10 days, then re-read
    if seen and 0 <= (today - seen).days <= 10:
        return "FOLLOWED"
    for when in (d(b.get("check_after")), d(((best or {}).get("entry") or {}).get("live_date"))):
        if when and today < when:
            return "WAIT_LAUNCH"
    if b.get("needs_us") or open_ask:
        return "NEEDS_US"
    if b.get("hold"):
        return "UNCHECKED"
    if b.get("chase"):
        return "NO_ANSWER" if n_chased >= FOLLOWUP_MAX_PER_SITE else "CHASE"
    named = st == "UNSURE" and "no link to us in the page code" not in str((best or {}).get("why", ""))
    if best is None or b.get("chrome_check") or named or st in (None, "BLOCKED", "UNREACHABLE", "NOT_CHECKED") or (best or {}).get("could_not_check"):
        return "UNCHECKED"
    return "NO_ANSWER" if n_chased >= FOLLOWUP_MAX_PER_SITE else "CHASE"


def badge_line(stat, bsites, prev, queued_sites=()):
    """The ONE line for the daily report: shown / followed / waiting launch / needs us / no answer / unchecked + what changed."""
    n = {}
    for s_ in stat.values():
        n[s_] = n.get(s_, 0) + 1
    nxt = sorted((str(bsites.get(dm, {}).get("check_after") or ""), dm) for dm, s_ in stat.items() if s_ == "WAIT_LAUNCH" and bsites.get(dm, {}).get("check_after"))
    changed = ["%s %s -> %s" % (dm, prev[dm].lower().replace("_", " "), s_.lower().replace("_", " "))
               for dm, s_ in sorted(stat.items()) if prev.get(dm) and prev[dm] != s_]
    new = [dm for dm in sorted(stat) if prev and dm not in prev]
    bits = changed[:6] + (["new on the list: " + ", ".join(new[:6])] if new else []) + (
        ["chase mail queued today: " + ", ".join(sorted(queued_sites)[:8])] if queued_sites else [])
    return "- BADGES: %d shown / %d followed / %d wait for launch%s / %d need us / %d no answer (chasing %d, 3 mails sent %d) / %d unchecked. Changed since the last run: %s." % (
        len(stat), n.get("FOLLOWED", 0), n.get("WAIT_LAUNCH", 0), " (next: %s re-read %s)" % (nxt[0][1], nxt[0][0]) if nxt else "",
        n.get("NEEDS_US", 0), n.get("CHASE", 0) + n.get("NO_ANSWER", 0), n.get("CHASE", 0), n.get("NO_ANSWER", 0), n.get("UNCHECKED", 0),
        "; ".join(bits) or "nothing")


# ---------- rules ----------
def issues_for(entry, prev, obs, today):
    """-> list of (code, detail). prev = last observation dict or None. Pure."""
    out = []
    st, pst = obs["state"], (prev or {}).get("state")
    cant = st in ("BLOCKED", "UNREACHABLE", "NOT_CHECKED")
    was_followed = bool(obs.get("last_followed"))
    # QA 8 Dec: LOST only after 2 checks in a row with the listing page gone (never on the first check of a row);
    # a page that loads without a direct link is UNSURE (needs a browser look), never LOST.
    if st == "NOT_FOUND" and was_followed and prev is not None and obs.get("misses", 0) >= 2:
        out.append(("LOST", "listing page gone %d checks in a row (HTTP %s); last followed %s" % (obs["misses"], obs["http"], obs["last_followed"])))
    elif st == "NOT_FOUND" and was_followed:
        out.append(("MISSING", "listing page gone (HTTP %s); re-checked next run before it counts as lost" % obs["http"]))
    elif st == "UNSURE" and (was_followed or (entry.get("expected") == "LIVE" and entry.get("expected_rel") == "followed")) and not entry.get("own"):
        out.append(("UNSURE", "%s; %s - check it in a browser" % ("was followed" if was_followed else "watch list says live + followed", obs.get("why", "no link in page code"))))
    if (prev or {}).get("lost_since") and st == "NOT_FOUND" and not any(k == "LOST" for k, _ in out):
        out.append(("LOST", "listing page gone since %s" % prev["lost_since"]))
    if pst == "FOLLOWED" and st == "NOFOLLOW":
        out.append(("TURNED_NOFOLLOW", "rel now %s" % obs["rel"]))
    unknown_before = pst in (None, "BLOCKED", "UNREACHABLE", "NOT_CHECKED")
    if st == "FOLLOWED" and ((not unknown_before and pst != "FOLLOWED")
                             or (unknown_before and entry.get("expected") in ("PENDING", "SCHEDULED"))):
        out.append(("NEW_FOLLOWED", "followed link to %s" % (obs["target"] or "/")))
    if st == "FOLLOWED" and prev and prev.get("target") and obs["target"] and prev["target"] != obs["target"]:
        out.append(("TARGET_CHANGED", "%s -> %s" % (prev["target"], obs["target"])))
    live_date = d(entry.get("live_date"))
    before_launch = live_date is not None and today < live_date
    if st == "NOFOLLOW" and entry.get("expected_rel") == "followed" and not before_launch             and not any(k == "TURNED_NOFOLLOW" for k, _ in out):
        out.append(("NOFOLLOW_BUT_PROMISED", "rel %s, we expected followed%s" % (obs["rel"], " (%s)" % entry["promise_note"] if entry.get("promise_note") else "")))
    if live_date and st != "FOLLOWED" and not cant and today >= live_date + datetime.timedelta(days=SCHEDULE_GRACE_DAYS):
        out.append(("SCHEDULED_PASSED", "date %s passed %d days ago, %s" % (live_date, (today - live_date).days, human_state(obs))))
    sub = d(entry.get("submitted"))
    if (entry.get("expected") == "PENDING" and not live_date and sub and st in ("NO_URL", "UNSURE", "NOT_FOUND")
            and (today - sub).days > REVIEW_DAYS):
        out.append(("REVIEW_OVERDUE", "submitted %s (%d days), %s" % (sub, (today - sub).days, human_state(obs))))
    if obs.get("noindex") and st in ("FOLLOWED", "NOFOLLOW"):
        out.append(("PAGE_NOINDEX", "listing page says noindex"))
    return out


def carry(prev, obs, entry, today_iso):
    """Adds last_followed + misses to this run's observation (pure). last_followed = the day we last saw a followed link
    (or 'watch list' when the curated row says live + followed); misses = checks in a row with the listing page gone."""
    o = dict(obs)
    p = prev or {}
    if o["state"] == "FOLLOWED":
        o["last_followed"], o["misses"] = today_iso, 0
        return o
    lf = p.get("last_followed") or ("watch list" if (prev is None and entry.get("expected") == "LIVE"
                                                      and entry.get("expected_rel") == "followed" and not entry.get("own")) else "")
    if lf:
        o["last_followed"] = lf
    o["misses"] = ((p.get("misses", 0) if p.get("state") == "NOT_FOUND" else 0) + 1) if o["state"] == "NOT_FOUND" else 0
    return o


def human_state(obs):
    return {"FOLLOWED": "followed link", "NOFOLLOW": "link is " + (obs.get("rel") or "nofollow"), "UNSURE": "page loads but no direct link to us (browser check needed)", "NOT_CHECKED": "not checked this run",
            "NOT_FOUND": "listing page not found", "NO_URL": "no listing page known yet", "BLOCKED": "bot wall",
            "UNREACHABLE": "site did not answer"}.get(obs["state"], obs["state"].lower())


def followup_kind(codes):
    for k in FOLLOW_KINDS:
        if k in codes:
            return k
    return None


def may_follow_up(site_mem, today):
    """site_mem: {"followups": [iso dates]}. -> (ok, reason)."""
    sent = sorted(x for x in (site_mem or {}).get("followups", []) if d(x))
    if len(sent) >= FOLLOWUP_MAX_PER_SITE:
        return False, "needs Director (%d follow-ups sent, no fix)" % len(sent)
    if sent and (today - d(sent[-1])).days < FOLLOWUP_GAP_DAYS:
        return False, "last follow-up %s (gap %d days)" % (sent[-1], FOLLOWUP_GAP_DAYS)
    return True, ""


def recent_outbox_mail(outbox_dir, domain, today, days=FOLLOWUP_GAP_DAYS):
    """True when any outbox job (sent / pending / failed) to this domain is younger than `days` (hand mails count too)."""
    if not outbox_dir:
        return False
    for sub in ("sent", "pending", "failed"):
        p = os.path.join(outbox_dir, "outbox", sub)
        if not os.path.isdir(p):
            continue
        for fn in os.listdir(p):
            if not fn.endswith(".json"):
                continue
            raw = load_json(os.path.join(p, fn), {})
            if not isinstance(raw, dict):
                continue
            job = raw.get("job") if isinstance(raw.get("job"), dict) else raw
            to = " ".join(x for x in (job.get("to") or []) + (job.get("cc") or []) if isinstance(x, str))
            if not any(reg_domain(a.split("@")[-1]) == domain for a in EMAIL_RE.findall(to)):
                continue
            stamp = str(raw.get("sent_at") or raw.get("failed_at") or "")
            m = re.match(r"(\d{4})(\d{2})(\d{2})T", stamp)
            when = d("%s-%s-%s" % m.groups()) if m else None
            if when is None or sub == "pending" or (today - when).days < days:
                return True                                   # no date known: be careful, count it as recent
    return False


def outbox_followup_dates(outbox_dir, domain):
    """Dates (YYYY-MM-DD) of this robot's own follow-up jobs to `domain` in the outbox (sent + pending)."""
    out = []
    for sub in ("sent", "pending"):
        p = os.path.join(outbox_dir or "", "outbox", sub)
        if not outbox_dir or not os.path.isdir(p):
            continue
        for fn in os.listdir(p):
            job = load_json(os.path.join(p, fn), {}) if fn.endswith(".json") else {}
            if not isinstance(job, dict) or job.get("source") != "backlink-watchdog":
                continue
            if not any(isinstance(a, str) and reg_domain(a.split("@")[-1]) == domain for a in job.get("to") or []):
                continue
            m = re.search(r"(\d{4}-\d{2}-\d{2})\.json$", fn)
            if m:
                out.append(m.group(1))
    return out


# ---------- follow-up mail (fixed template; no AI) ----------
def render_followup(site, kind, f):
    """f: facts dict(listing_url, submitted, live_date, days, rel, badge, promise, target). Only true facts are used."""
    name = site
    url = f.get("listing_url") or ""
    sub = f.get("submitted") or ""
    lines = {
        "SCHEDULED_PASSED": "Our listing was scheduled to go live on %s, and we cannot find a followed link to %s on it yet%s." % (
            f.get("live_date"), SH.NAME, " (we checked %s)" % url if url else ""),
        "REVIEW_OVERDUE": "We submitted InayaFlow%s and we cannot find the listing live yet%s." % (
            " on %s" % sub if sub else "", " (we checked %s)" % url if url else ""),
        "NOFOLLOW_BUT_PROMISED": "Thank you for listing InayaFlow at %s. The link to %s on that page is marked %s, and we expected a followed link." % (
            url, SH.NAME, f.get("rel") or "nofollow"),
        "TURNED_NOFOLLOW": "Thank you for listing InayaFlow at %s. The link to %s on that page changed to %s recently." % (url, SH.NAME, f.get("rel") or "nofollow"),
        "LOST": "Our listing at %s no longer shows a link to %s." % (url, SH.NAME),
        BADGE_KIND: ("Thank you for listing InayaFlow at %s. The link to %s on that page is marked %s, and we expected a followed link." % (url, SH.NAME, f.get("rel"))
                     if url and f.get("rel") in ("nofollow", "ugc", "sponsored") else
                     "We cannot find a followed link to %s on our listing yet (we checked %s)." % (SH.NAME, url) if url else
                     "We cannot find our InayaFlow listing on %s yet." % name),
    }
    ask = {"SCHEDULED_PASSED": "Could you let us know if anything is still needed from our side for the listing to go live?",
           "REVIEW_OVERDUE": "Could you let us know if anything is still needed from our side for the review?",
           "NOFOLLOW_BUT_PROMISED": "Could you let us know if anything is still needed from our side for the link to be followed?",
           "TURNED_NOFOLLOW": "Could you let us know if anything is needed from our side for the link to be followed again?",
           "LOST": "Could you let us know if the listing was changed on purpose, or if anything is needed from our side?",
           BADGE_KIND: "Could you let us know if anything is still needed from our side for the listing to be live with a followed link?"}
    body = ["Hello %s team," % name, "", lines[kind]]
    if f.get("badge"):
        body.append("Your badge is live on our homepage: %s/" % SH.ORIGIN)
    if f.get("promise"):
        body.append('Your site says: "%s"' % f["promise"])
    body += ["", ask[kind], "", "Thank you,", "The InayaFlow team", "contact@inayaflow.ai"]
    subj = {"SCHEDULED_PASSED": "InayaFlow listing on %s: scheduled date passed" % name,
            "REVIEW_OVERDUE": "InayaFlow listing on %s: review status" % name,
            "LOST": "InayaFlow listing on %s: link missing" % name}.get(kind, "InayaFlow listing on %s: link status" % name)
    return subj, "\n".join(body) + "\n"


def guardrail(subject, body, site_domain):
    """-> list of problems (empty = ok). No money words, no I/me/my, links only to inayaflow.ai or the site's own domain."""
    bad = []
    text = subject + "\n" + body
    if MONEY_RE.search(text):
        bad.append("money word")
    if FIRST_PERSON_RE.search(text):
        bad.append("first person")
    for u in URL_RE.findall(text):
        dom = reg_domain(u.rstrip(".,;:"))
        if dom not in SH.HOSTS + (site_domain,):
            bad.append("link to " + dom)
    if len(body) > 1400 or len(subject) > 120:
        bad.append("too long")
    if "\n" in subject:
        bad.append("bad subject")
    return bad


def safe_mail(site, kind, facts):
    """Template + guardrail. When the quoted promise trips the guardrail it is dropped once; still bad -> None."""
    subj, body = render_followup(site, kind, facts)
    bad = guardrail(subj, body, site)
    if bad and facts.get("promise"):
        facts = dict(facts, promise="")
        subj, body = render_followup(site, kind, facts)
        bad = guardrail(subj, body, site)
    return (subj, body, []) if not bad else (None, None, bad)


# ---------- support contact + dofollow promise from the site's OWN pages ----------
PREFERRED = ("support", "hello", "contact", "team", "help", "info", "admin", "founder")
PROMISE_RE = re.compile(r"[^.<>\n]{0,140}\bdo-?follow\b[^.<>\n]{0,140}", re.I)


def pick_email(texts, domain):
    found = []
    for t in texts:
        for m in EMAIL_RE.findall(t or ""):
            m = m.strip(".").lower()
            if reg_domain(m.split("@")[-1]) == domain and not re.match(r"(no-?reply|donotreply|mailer-daemon|bounce)", m) \
                    and not re.search(r"\.(png|jpe?g|svg|webp|gif)$", m) and m not in found:
                found.append(m)
    found.sort(key=lambda a: next((i for i, p in enumerate(PREFERRED) if a.startswith(p)), 99))
    return found[0] if found else ""


def find_promise(texts):
    for t in texts:
        plain = re.sub(r"<[^>]+>", " ", t or "")
        plain = re.sub(r"\s+", " ", plain)
        m = PROMISE_RE.search(plain)
        if m:
            return m.group(0).strip()[:200]
    return ""


def discover_contact(domain):
    """GETs on the site's own pages only. -> dict(email, promise, checked)."""
    texts = []
    for path in ("/", "/contact", "/about", "/faq", "/terms"):
        st, body, _h, bl = fetch("https://" + domain + path)
        if st == 200 and not bl:
            texts.append(body)
        if pick_email(texts, domain) and find_promise(texts):
            break
    return {"email": pick_email(texts, domain), "promise": find_promise(texts)}


# ---------- totals / report ----------
def totals(entries, obs):
    """Outside followed SITES (distinct domains, own platforms left out) and other counts."""
    fol, nof, own_fol = set(), set(), set()
    for e in entries:
        o = obs.get(entry_key(e), {})
        if o.get("state") == "FOLLOWED":
            (own_fol if e.get("own") else fol).add(e["domain"])
        elif o.get("state") == "NOFOLLOW" and not e.get("own"):
            nof.add(e["domain"])
    nof -= fol
    states = {}
    for e in entries:
        s = obs.get(entry_key(e), {}).get("state", "NOT_CHECKED")
        states[s] = states.get(s, 0) + 1
    return {"followed_sites": len(fol), "nofollow_sites": len(nof), "own_followed": len(own_fol), "states": states,
            "followed_list": sorted(fol)}


def delta(history, today, days, now_val):
    want = (today - datetime.timedelta(days=days)).isoformat()
    older = [h for h in history if h.get("date", "") <= want]
    if not older:
        return "n/a"
    v = now_val - older[-1].get("followed_sites", 0)
    return "%+d" % v


def suggestions(alerts, chrome_jobs, badge_flags, today):
    """3 short next steps, most useful first (pure)."""
    out = []
    by = {}
    for a in alerts:
        by.setdefault(a["code"], []).append(a)
    for code, msg in (("LOST", "%s lost its followed link: open the listing and the site's dashboard, then decide (re-submit or ask)."),
                      ("TURNED_NOFOLLOW", "%s turned nofollow: check if their badge rule changed and if our badge is still on the homepage."),
                      ("SCHEDULED_PASSED", "%s: scheduled date passed, no followed link: check the dashboard (Chrome job)."),
                      ("NOFOLLOW_BUT_PROMISED", "%s: live but nofollow although we expected followed: check badge verification in the dashboard.")):
        for a in by.get(code, [])[:2]:
            out.append(msg % a["domain"])
    for a in by.get("UNSURE", [])[:2]:
        out.append("%s: page loads but no direct link in its code: open it in Chrome and read the link." % a["domain"])
    for a in by.get("MISSING", [])[:1]:
        out.append("%s: listing page gone today; the robot re-checks tomorrow before calling it lost." % a["domain"])
    for b in badge_flags[:2]:
        out.append("We show the %s badge but get %s from them: keep it only while their listing is pending; remove it if they refuse a followed link." % (
            b["domain"], b["why"]))
    if by.get("REVIEW_OVERDUE"):
        out.append("%d submissions are past %d days with no listing: let the follow-ups ask (switch on) or close the oldest as dead." % (
            len(by["REVIEW_OVERDUE"]), REVIEW_DAYS))
    if not out:
        out.append("No problems today. Keep the badges of pending launches on the homepage until each one is live and followed.")
    seen, final = set(), []
    for s in out:
        if s not in seen:
            seen.add(s)
            final.append(s)
    return final[:3]


def table(head, rows):
    if not rows:
        return "None.\n"
    t = "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n"
    for r in rows:
        t += "| " + " | ".join(cell(x) for x in r) + " |\n"
    return t


# ---------- main ----------
def main():
    today = datetime.datetime.now(datetime.timezone.utc).date()
    t_iso = today.isoformat()
    watchlist = load_json(WATCHLIST, {"entries": []})
    live_rows = parse_live_links(read(os.path.join(OPS, "live_links.md")))
    entries = build_watch(watchlist, live_rows)
    bsites = badge_sites(load_json(BADGE_MAP, {}))
    add_badge_entries(entries, bsites)
    import actions as ba                                          # lazy: actions.py imports this module
    act_rows = ba.parse_rows(read(ACTIONS))
    act_sites = {r["site"] for r in ba.open_rows(act_rows)}
    bounced = {r["site"] for r in act_rows if r.get("kind") == "BOUNCE" and r.get("status", "").upper() == "OPEN"}   # 15 Dec: a chase mail came back
    entries.sort(key=lambda e_: 0 if e_["domain"] in act_sites else 1)   # sites with an open mail ask are checked first (MAX_CHECKS)
    state = load_json(STATE, {})
    prev_obs = state.get("obs", {})
    site_mem = state.get("sites", {})
    contacts = state.get("contacts", {})
    history = state.get("history", [])

    # 1-3: check every listing once (same URL is fetched once)
    obs, cache, alerts, checked = {}, {}, [], 0
    for e in entries:
        k, url = entry_key(e), e.get("listing_url", "")
        if url and url not in cache and checked < MAX_CHECKS:
            cache[url] = observe(url)
            checked += 1
        o = cache.get(url) if url else observe("")
        if o is None:
            o = {"state": "NOT_CHECKED", "rel": "", "target": "", "noindex": False, "http": 0}
        p = prev_obs.get(k)
        if o["state"] in ("BLOCKED", "UNREACHABLE", "NOT_CHECKED") and p:
            o = dict(p, could_not_check=o["state"])                 # keep the last known state; no alert from a bot wall
        o["checked"] = t_iso
        if not o.get("could_not_check"):
            o = carry(p, o, e, t_iso)
        obs[k] = o
        if o.get("could_not_check"):
            continue
        found = issues_for(e, p, o, today)
        if any(c_ == "LOST" for c_, _ in found) and o["state"] != "FOLLOWED":
            o["lost_since"] = (p or {}).get("lost_since") or t_iso     # stays open until the followed link is back
        for code, detail in found:
            alerts.append({"code": code, "domain": e["domain"], "url": url, "detail": detail, "key": k})

    # 4: badges / swaps on our homepage
    badges, home_ok = {}, 0
    for u in HOME_PAGES:
        st, body, _h, bl = fetch(u)
        if st == 200 and not bl:
            home_ok += 1
            for dom, b in outbound_badges(body, u).items():
                badges.setdefault(dom, dict(b, page=norm_path(u)))
    dom_best = {}
    rank = {"FOLLOWED": 0, "NOFOLLOW": 1, "UNSURE": 2, "NOT_FOUND": 3, "NO_URL": 4}
    for e in entries:
        o = obs.get(entry_key(e), {})
        cur = dom_best.get(e["domain"])
        if cur is None or rank.get(o.get("state"), 9) < rank.get(cur.get("state"), 9):
            dom_best[e["domain"]] = dict(o, entry=e)
    badge_rows, badge_flags = [], []
    for dom in sorted(badges):
        b, best = badges[dom], dom_best.get(dom)
        if best is None:
            why, theirs = "not on our watch list", "unknown"
        else:
            theirs = human_state(best) if best.get("state") else "not checked"
            why = "" if best.get("state") == "FOLLOWED" else theirs
        sched = (best or {}).get("entry", {}).get("live_date", "")
        badge_rows.append([dom, b["page"], rel_kind(b["rel"]), theirs, sched or "-", "OK" if not why else "FLAG"])
        if why:
            badge_flags.append({"domain": dom, "why": why, "date": sched})

    # 4b (15 Dec): one status per badge site; a site that should be followed by now and is not gets a chase (BADGE_NOT_FOLLOWED)
    for dm, b_ in bsites.items():
        got = sorted(set(site_mem.get(dm, {}).get("followups", [])) | {x for x in (b_.get("chased") or []) if d(x)})
        if got:
            site_mem.setdefault(dm, {})["followups"] = got      # chase mails sent by hand count toward the max of 3
    if OUTBOX:      # QA 8 Dec: follow-ups already in the outbox always count toward the gap and the max of 3
        for site_ in {a["domain"] for a in alerts} | set(badges):
            got = sorted(set(site_mem.get(site_, {}).get("followups", [])) | set(outbox_followup_dates(OUTBOX, site_)))
            if got:
                site_mem.setdefault(site_, {})["followups"] = got
    bstat, badge_chrome = {}, []
    for dom in sorted(badges):
        best, b_ = dom_best.get(dom), bsites.get(dom, {})
        s_ = badge_status(best, b_, today, len(site_mem.get(dom, {}).get("followups", [])), dom in act_sites)
        if s_ in ("CHASE", "NO_ANSWER") and dom not in bsites:
            s_ = "UNCHECKED"                                     # only sites on the curated badge list are chased by mail
        bstat[dom] = s_
        e_ = (best or {}).get("entry") or {}
        where = e_.get("dashboard") or e_.get("listing_url") or "https://" + dom
        if s_ == "NEEDS_US" and b_.get("needs_us"):
            badge_chrome.append([dom, "BADGE: OUR STEP", b_["needs_us"], b_.get("dashboard") or where])
        elif s_ == "UNCHECKED":
            badge_chrome.append([dom, "BADGE: READ IN CHROME", b_.get("hold") or "the robot cannot read this listing (bot wall, built by script, or no listing page known): "
                                 "open it, read the rel of the link to %s, record the listing URL" % SH.NAME, where])
        elif s_ in ("CHASE", "NO_ANSWER") and best is not None:
            alerts.append({"code": BADGE_KIND, "domain": dom, "url": e_.get("listing_url", ""), "key": entry_key(e_),
                           "detail": "their badge is on our homepage, %s" % human_state(best)})

    # open issues: remember the first day each was seen; change alerts are "new" only today
    open_prev = state.get("open", {})
    open_now, new_alerts = {}, []
    for a in alerts:
        ik = a["code"] + "|" + a["key"]
        first = open_prev.get(ik, t_iso) if a["code"] not in NEW_ONLY else t_iso
        a["first"] = first
        if a["code"] not in NEW_ONLY:
            open_now[ik] = first
        if first == t_iso:
            new_alerts.append(a)

    # 5b: listing / badge mail asks (13 Dec)
    rv = ba.review(act_rows, entries, obs, prev_obs, state.get("actions", {}), today, entry_key)

    # 5: follow-ups (watch-list sites only; never cold prospects)
    queued, would, held, chrome, director = [], [], [], [], []
    discovered = 0
    by_site = {}
    chrome_seen = set()
    for a in alerts:
        st_ = obs.get(a["key"], {}).get("state")
        if a["code"] in ("MISSING", "UNSURE") or (a["code"] in FOLLOW_KINDS and a["code"] != BADGE_KIND and st_ == "UNSURE"):
            if a["domain"] not in chrome_seen:          # QA 8 Dec: never mail on UNSURE or a first miss
                chrome_seen.add(a["domain"])
                e_ = next((x for x in entries if entry_key(x) == a["key"]), {})
                chrome.append([a["domain"], a["code"], a["detail"], e_.get("dashboard") or a["url"] or "https://" + a["domain"]])
            continue
        if a["code"] in FOLLOW_KINDS:
            by_site.setdefault(a["domain"], []).append(a)
    entry_by_key = {entry_key(e): e for e in entries}
    for site in sorted(by_site, key=lambda s_: (FOLLOW_KINDS.index(followup_kind([a_["code"] for a_ in by_site[s_]])), s_)):
        if site in chrome_seen:
            continue
        group = by_site[site]
        e = entry_by_key[group[0]["key"]]
        if e.get("own"):
            continue
        kind = followup_kind([a["code"] for a in group])
        if site in rv["sites"]:
            held.append([site, kind, "they wrote to us with an ask / status that is still OPEN (backlink actions): do that first, no chase mail"])
            continue
        a = next(x for x in group if x["code"] == kind)
        if kind in ("REVIEW_OVERDUE", "SCHEDULED_PASSED") and e.get("expected_rel") in ("nofollow", "ugc", "sponsored") \
                and not e.get("promise_note"):
            continue                                                 # chasing a nofollow-only site is no use
        ok, why = may_follow_up(site_mem.get(site), today)
        if not ok:
            if "needs Director" in why:
                director.append([site, kind, why + ("; BADGE REMOVAL CANDIDATE: Imran decides, the robot never removes a badge" if site in badges else "")])
            else:
                held.append([site, kind, why])
            continue
        c = contacts.get(site)
        if site in bounced:                                           # 15 Dec: never mail a dead address twice
            chrome.append([site, kind, a["detail"] + "; our chase mail BOUNCED: use the contact form on https://%s" % site,
                           e.get("dashboard") or "https://" + site])
            continue
        if (e.get("support") or "").lower().startswith("dashboard"):
            chrome.append([site, kind, a["detail"], e.get("dashboard") or e.get("listing_url") or "https://" + site])
            continue
        email = e.get("support") if EMAIL_RE.fullmatch(e.get("support") or "") else ""
        if not email:
            if c is None or (d(c.get("checked")) and (today - d(c["checked"])).days > CONTACT_REFRESH_DAYS):
                if discovered >= MAX_DISCOVER:
                    held.append([site, kind, "support contact not looked up yet (run cap %d), next run" % MAX_DISCOVER])
                    continue
                discovered += 1
                c = dict(discover_contact(site), checked=t_iso)
                contacts[site] = c
            email = c.get("email", "")
        if not email:
            chrome.append([site, kind, a["detail"] + "; no support e-mail on their site: use the contact form on https://%s" % site,
                           e.get("dashboard") or e.get("listing_url") or "https://" + site])
            continue
        o = obs.get(a["key"], {})
        facts = {"listing_url": a["url"], "submitted": e.get("submitted", ""), "live_date": e.get("live_date", ""),
                 "rel": o.get("rel", ""), "badge": site in badges, "promise": (c or {}).get("promise", "")}
        subj, body, bad = safe_mail(site, kind, facts)
        if bad:
            held.append([site, kind, "guardrail: " + ", ".join(bad)])
            continue
        if OUTBOX and recent_outbox_mail(OUTBOX, site, today):
            held.append([site, kind, "we wrote to them in the last %d days (outbox)" % FOLLOWUP_GAP_DAYS])
            continue
        item = {"site": site, "kind": kind, "to": email, "subject": subj, "body": body}
        if len(queued) + len(would) >= FOLLOWUP_MAX_PER_RUN:
            held.append([site, kind, "run cap %d reached, next run" % FOLLOWUP_MAX_PER_RUN])
            continue
        if FOLLOWUPS_ON and not DRY and OUTBOX:
            jid = "watchdog-%s-%s" % (re.sub(r"[^a-z0-9]", "-", site)[:40], t_iso)
            job = {"id": jid, "to": [email], "subject": subj, "body": body, "source": "backlink-watchdog", "kind": kind}
            write(os.path.join(OUTBOX, "outbox", "pending", jid + ".json"), json.dumps(job, indent=2, ensure_ascii=False))
            site_mem.setdefault(site, {}).setdefault("followups", []).append(t_iso)
            queued.append(item)
        else:
            would.append(item)

    chrome = rv["chrome"] + badge_chrome + chrome                    # 13 Dec: mail asks at the TOP; 15 Dec: then badge sites, then the rest
    for q_ in queued + would:
        if bstat.get(q_["site"]) == "CHASE" and len(site_mem.get(q_["site"], {}).get("followups", [])) >= FOLLOWUP_MAX_PER_SITE:
            bstat[q_["site"]] = "NO_ANSWER"                          # the 3rd and last chase went out today
    bline = badge_line(bstat, bsites, state.get("badge_status", {}), [q_["site"] for q_ in queued if q_["site"] in bstat])

    # 6: report
    tot = totals(entries, obs)
    d1, d7 = delta(history, today, 1, tot["followed_sites"]), delta(history, today, 7, tot["followed_sites"])
    sugg = suggestions(alerts, chrome, badge_flags, today)
    mode = "DRY RUN (nothing queued, memory not saved)" if DRY else ("follow-ups ON" if FOLLOWUPS_ON else "follow-ups OFF (WATCHDOG_FOLLOWUPS=0)")
    pend = sum(1 for e in entries if obs.get(entry_key(e), {}).get("state") in ("NO_URL", "UNSURE", "NOT_FOUND"))
    head = ["## BACKLINKS (watchdog %s, %s)" % (t_iso, mode), "",
            "- Outside sites with a live FOLLOWED link now: **%d** (vs yesterday %s, vs 7 days %s). Live nofollow-only sites: %d. Own posts followed: %d." % (
                tot["followed_sites"], d1, d7, tot["nofollow_sites"], tot["own_followed"]),
            "- Watched listings: %d (pages checked %d; waiting / no link yet %d; bot wall or no answer, last state kept: %d)." % (
                len(entries), checked, pend, sum(1 for o in obs.values() if o.get("could_not_check"))),
            "- New alerts today: %d. Open issues: %d (%s)." % (len(new_alerts), len(alerts), ", ".join(
                "%s %d" % (k, n) for k, n in sorted(count_codes(alerts).items())) or "none"),
            "- Badges/swaps on our homepage: %d, flagged (no followed link back): %d." % (len(badge_rows), len(badge_flags)),
            bline,
            "- Follow-ups: queued %d, would send (switch off or dry run) %d, waiting for the 3-day gap %d, needs Director %d, Chrome jobs %d." % (
                len(queued), len(would), len(held), len(director), len(chrome)),
            "- Listing mail asks (ops/backlink_actions.md): open %d (to do %d, they say done %d), %s today %d, needs Director (open > %d days) %d." % (
                rv["stats"]["open"], rv["stats"]["action"], rv["stats"]["said_done"], "closed" if not DRY else "would close",
                rv["stats"]["done_now"], ba.DIRECTOR_DAYS, rv["stats"]["director"]), ""]
    if rv["director"]:
        head += ["NEEDS DIRECTOR (listing mail asks open > %d days):" % ba.DIRECTOR_DAYS, ""] + ["- " + x for x in rv["director"][:8]] + [""]
    if rv["chrome"]:
        head += ["Mail asks to do in Chrome (top of the Chrome jobs):", ""] + [
            "- %s (%s): %s" % (c_[0], c_[1], cell(c_[2], 160)) for c_ in rv["chrome"][:5]] + [""]
    head += ["Next steps:"]
    head += ["%d. %s" % (i + 1, s) for i, s in enumerate(sugg)] + [""]
    imp = [a for a in new_alerts if a["code"] in ("LOST", "TURNED_NOFOLLOW", "NEW_FOLLOWED", "SCHEDULED_PASSED", "NOFOLLOW_BUT_PROMISED")]
    if imp:
        head += ["New today:", ""] + ["- %s %s: %s" % (a["code"], a["domain"], a["detail"]) for a in imp[:12]] + [""]
    head += ["Full list: genie ops-directory-logs ops/backlink_watchdog.md", ""]
    section = "\n".join(head)
    L = ["# Backlink watchdog", "", "Made %s UTC. Read-only checks (GET, browser user agent, %.1f s gap). Mode: %s." % (
        datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M"), GAP, mode), "",
        section.replace("## BACKLINKS", "## Summary: BACKLINKS", 1),
        "## New alerts today", "", table(["alert", "site", "detail", "listing"], [[a["code"], a["domain"], a["detail"], a["url"]] for a in new_alerts]),
        "## All open issues", "", table(["alert", "site", "first seen", "detail", "listing"],
                                       [[a["code"], a["domain"], a["first"], a["detail"], a["url"]] for a in sorted(alerts, key=lambda x: (FOLLOW_ORDER(x["code"]), x["domain"]))]),
        "## Badges / swaps on our homepage (SWAP RULE: a badge stays only while they give a followed link or the launch is pending)", "",
        table(["partner", "our page", "our link rel", "their link to us", "their scheduled date", "check"], badge_rows),
        "## Badge sites: one status each (15 Dec; the robot never removes a badge)", "",
        table(["site", "status", "chase mails sent", "their link to us", "note"],
              [[dm, bstat[dm], str(len(site_mem.get(dm, {}).get("followups", []))), human_state(dom_best[dm]) if dom_best.get(dm) and dom_best[dm].get("state") else "no listing watched",
                bsites.get(dm, {}).get("needs_us") or bsites.get(dm, {}).get("note") or ""] for dm in sorted(bstat, key=lambda x: (bstat[x], x))]),
        "## Follow-ups queued for the outbox (sent from contact@ by the outbox robot)", "",
        table(["site", "kind", "to", "subject"], [[q["site"], q["kind"], q["to"], q["subject"]] for q in queued]),
        "## Follow-ups it WOULD send (switch off or dry run)", "",
        table(["site", "kind", "to", "subject"], [[q["site"], q["kind"], q["to"], q["subject"]] for q in would]),
    ]
    if would:
        L += ["Example (first one, exact text):", "", "```", "Subject: " + would[0]["subject"], "", would[0]["body"].rstrip(), "```", ""]
    L += ["## Waiting (3-day gap, guardrail, recent mail)", "", table(["site", "kind", "why"], held),
          "## Needs Director (3 follow-ups sent, still not fixed)", "", table(["site", "kind", "why"], director),
          "## Chrome jobs for the Director (mail asks first; then no support e-mail on their site, or dashboard only)", "",
          table(["site", "kind", "what is wrong", "where to look"], chrome),
          "## Listing mail asks (ops/backlink_actions.md, from the email replier)", "",
          table(["mail date (UTC)", "site", "kind", "what they ask / say", "status today"], rv["table"]),
          "## Followed sites now", "", ", ".join(tot["followed_list"]) or "none", "",
          "## Every watched listing", "",
          table(["site", "expected", "state", "rel", "our page", "noindex", "scheduled", "submitted", "listing", "source"],
                [[e["domain"] + (" (own)" if e.get("own") else ""), e.get("expected", ""), obs.get(entry_key(e), {}).get("state", ""),
                  obs.get(entry_key(e), {}).get("rel", ""), obs.get(entry_key(e), {}).get("target", "") or e.get("target", ""),
                  "yes" if obs.get(entry_key(e), {}).get("noindex") else "", e.get("live_date", ""), e.get("submitted", ""),
                  e.get("listing_url", ""), e.get("source", "")] for e in sorted(entries, key=lambda x: x["domain"])]),
          "## How it works", "",
          "Sources: ops/backlink_watchlist.json (curated: dates, support contact, expected rel) + ops/live_links.md (link checker, daily). "
          "Alerts: LOST, TURNED_NOFOLLOW, NEW_FOLLOWED, TARGET_CHANGED (change vs last run); SCHEDULED_PASSED (%d-day grace), "
          "REVIEW_OVERDUE (> %d days, no listing), NOFOLLOW_BUT_PROMISED, PAGE_NOINDEX (open until fixed). "
          "Follow-ups: max 1 per site per %d days, max %d per site, max %d per run, kill switch WATCHDOG_FOLLOWUPS=0." % (
              SCHEDULE_GRACE_DAYS, REVIEW_DAYS, FOLLOWUP_GAP_DAYS, FOLLOWUP_MAX_PER_SITE, FOLLOWUP_MAX_PER_RUN), ""]
    write(REPORT, "\n".join(L))
    write(SECTION, section)
    if not DRY:
        history = [h for h in history if h.get("date") != t_iso] + [{"date": t_iso, "followed_sites": tot["followed_sites"],
                                                                      "nofollow_sites": tot["nofollow_sites"]}]
        write(STATE, json.dumps({"obs": obs, "open": open_now, "sites": site_mem, "contacts": contacts, "history": history[-60:],
                                 "actions": rv["mem"], "badge_status": bstat, "last_run": t_iso}, indent=1, ensure_ascii=False, sort_keys=True))
        if rv["updates"]:
            write(ACTIONS, ba.merge(read(ACTIONS), (), rv["updates"]))
        if ACTION_UPDATES_OUT:
            write(ACTION_UPDATES_OUT, json.dumps(rv["updates"], indent=1, ensure_ascii=False))
    print("watchdog: watched=%d checked=%d followed_sites=%d nofollow_sites=%d new_alerts=%d open=%d badges=%d badge_flags=%d "
          "queued=%d would=%d held=%d director=%d chrome=%d home_pages=%d dry=%s followups=%s "
          "actions_open=%d actions_done=%d actions_director=%d" % (
              len(entries), checked, tot["followed_sites"], tot["nofollow_sites"], len(new_alerts), len(alerts), len(badge_rows),
              len(badge_flags), len(queued), len(would), len(held), len(director), len(chrome), home_ok, DRY, FOLLOWUPS_ON,
              rv["stats"]["open"], rv["stats"]["done_now"], rv["stats"]["director"]))
    return 0


def count_codes(alerts):
    c = {}
    for a in alerts:
        c[a["code"]] = c.get(a["code"], 0) + 1
    return c


def FOLLOW_ORDER(code):
    order = ["LOST", "TURNED_NOFOLLOW", "MISSING", "UNSURE", "SCHEDULED_PASSED", "NOFOLLOW_BUT_PROMISED", "PAGE_NOINDEX", "NEW_FOLLOWED", "TARGET_CHANGED", "REVIEW_OVERDUE"]
    return order.index(code) if code in order else 99


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("watchdog: FAILED %s" % type(e).__name__)
        sys.exit(1)
