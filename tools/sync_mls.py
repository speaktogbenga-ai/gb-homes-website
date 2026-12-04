#!/usr/bin/env python3
"""
GB Homes: copy listings from the MLS® (CREA's DDF® Web API) into the website.

What it does
------------
1. Signs in to CREA's DDF® Web API with the feed's Client ID and Secret.
2. Downloads the listings in the feed (optionally narrowed by MLS_FILTER).
3. Rewrites js/mls-listings.js with those listings. Listings that are no longer
   in the feed disappear on the next run, as CREA's rules require.

It runs by itself on GitHub every few hours (.github/workflows/sync-mls.yml).
The secret keys live in GitHub's "Secrets", never in the website's files.

Settings (environment variables / GitHub secrets)
-------------------------------------------------
DDF_CLIENT_ID       required. From the DDF® dashboard (Data Feeds page).
DDF_CLIENT_SECRET   required. From the same place.
MLS_FILTER          optional OData filter, e.g.  ListAgentKey eq '1234567'
                    or  ListOfficeKey eq '98765'  to show only your own or
                    your brokerage's listings. Leave empty to show the whole feed.
MLS_MAX             optional, most listings to keep (default 200).
DDF_TOKEN_URL       optional, defaults to CREA's sign-in address below.
DDF_API_URL         optional, defaults to CREA's Web API address below.

With no Client ID/Secret the script does nothing and leaves the file alone,
so the site keeps working exactly as before.

Test without credentials:  python3 tools/sync_mls.py --sample
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "js", "mls-listings.js")

TOKEN_URL = os.environ.get("DDF_TOKEN_URL") or "https://identity.crea.ca/connect/token"
API_URL = (os.environ.get("DDF_API_URL") or "https://ddfapi.realtor.ca/odata/v1").rstrip("/")
PAGE = 100


# ---------------------------------------------------------------- HTTP helpers
def http(url, data=None, headers=None, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers or {})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(2 ** i * 3)
                continue
            body = e.read().decode("utf-8", "replace")[:500]
            raise SystemExit("MLS sync: %s returned %s: %s" % (url.split("?")[0], e.code, body))
        except urllib.error.URLError:
            if i < tries - 1:
                time.sleep(2 ** i * 3)
                continue
            raise


def get_token(client_id, secret):
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": secret,
        "scope": "DDFApi_Read",
    }).encode()
    res = http(TOKEN_URL, body, {"Content-Type": "application/x-www-form-urlencoded"})
    if not res.get("access_token"):
        raise SystemExit("MLS sync: sign-in worked but no access token came back.")
    return res["access_token"]


def fetch_all(token, flt, limit):
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
    rows, skip = [], 0
    while len(rows) < limit:
        q = {"$top": str(min(PAGE, limit - len(rows))), "$skip": str(skip)}
        if flt:
            q["$filter"] = flt
        res = http(API_URL + "/Property?" + urllib.parse.urlencode(q), headers=headers)
        batch = res.get("value", [])
        rows.extend(batch)
        if len(batch) < int(q["$top"]):
            break
        skip += len(batch)
    return rows


def lookup(token, kind, key, cache):
    """Member / Office names, needed for the 'Listed by' credit."""
    if not key:
        return {}
    ck = kind + ":" + str(key)
    if ck not in cache:
        try:
            cache[ck] = http("%s/%s('%s')" % (API_URL, kind, urllib.parse.quote(str(key))),
                             headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
        except SystemExit:
            cache[ck] = {}
    return cache[ck]


# ---------------------------------------------------------------- mapping
def first(*vals):
    for v in vals:
        if v not in (None, "", [], {}):
            return v
    return None


def as_text(v):
    if isinstance(v, list):
        return " ".join(str(x) for x in v if x)
    return str(v or "")


def home_type(p):
    words = " ".join(as_text(p.get(k)) for k in
                     ("PropertySubType", "StructureType", "ArchitecturalStyle", "CommonInterest", "PropertyType")).lower()
    if "semi" in words:
        return "Semi-detached"
    if "town" in words or "row" in words:
        return "Townhouse"
    if "condo" in words or "apartment" in words:
        return "Condo"
    if any(w in words for w in ("duplex", "triplex", "fourplex", "multi", "multiplex")):
        return "Multiplex"
    if "vacant" in words or "land" in words:
        return "Land"
    if "commercial" in words or "business" in words or "industrial" in words:
        return "Commercial"
    return "House"


def status(p):
    s = (p.get("StandardStatus") or p.get("MlsStatus") or "Active").lower()
    if "pending" in s or "contract" in s or "conditional" in s:
        return "Conditionally sold"
    if "lease" in s and "active" not in s:
        return "Leased"
    if "sold" in s or "closed" in s:
        return "Sold"
    if "active" in s or "new" in s or not s:
        return "For sale"
    return None  # expired, withdrawn, cancelled: don't show


def photos(p):
    media = p.get("Media") or []
    media = [m for m in media if isinstance(m, dict) and m.get("MediaURL")]
    media.sort(key=lambda m: (m.get("Order") is None, m.get("Order") or 0))
    urls = [m["MediaURL"] for m in media if str(m.get("MediaCategory", "Photo")).lower() in ("photo", "property photo", "")]
    return (urls or [m["MediaURL"] for m in media])[:20]


def money(v):
    try:
        n = float(v)
        return int(n) if n > 0 else None
    except (TypeError, ValueError):
        return None


def num(v):
    try:
        n = float(v)
        return (int(n) if n == int(n) else n) if n > 0 else None
    except (TypeError, ValueError):
        return None


PROVINCES = {"ontario": "ON", "quebec": "QC", "british columbia": "BC", "alberta": "AB", "manitoba": "MB",
             "saskatchewan": "SK", "nova scotia": "NS", "new brunswick": "NB", "newfoundland & labrador": "NL",
             "prince edward island": "PE"}


def to_listing(p, agent, office):
    st = status(p)
    if not st:
        return None
    key = str(first(p.get("ListingKey"), p.get("ListingId")) or "")
    mls = str(first(p.get("ListingId"), p.get("ListingKey")) or "")
    city = first(p.get("City"), "") or ""
    unit = p.get("UnitNumber")
    street = first(p.get("UnparsedAddress"),
                   " ".join(str(x) for x in (p.get("StreetNumber"), p.get("StreetName"), p.get("StreetSuffix")) if x)) or ""
    if unit and street and str(unit) not in street:
        street = "%s - %s" % (unit, street)
    beds = num(first(p.get("BedroomsTotal"), p.get("BedroomsAboveGrade")))
    baths = num(first(p.get("BathroomsTotalInteger"), p.get("BathroomsTotal")))
    kind = home_type(p)
    lease = (p.get("TotalActualRent") or p.get("LeaseAmount")) and not p.get("ListPrice")
    noun = kind.lower() + (" home" if kind in ("Semi-detached", "Townhouse") else "")
    title = ("%s-bedroom %s" % (beds, noun) if beds else kind)
    if lease:
        title += " for lease"
    sqft = first(p.get("LivingArea"), p.get("BuildingAreaTotal"))
    agent_name = " ".join(x for x in (agent.get("MemberFirstName"), agent.get("MemberLastName")) if x) or None
    return {
        "id": "mls-" + "".join(c for c in key if c.isalnum() or c in "-_").lower(),
        "source": "mls",
        "status": st,
        "type": kind,
        "title": title[:1].upper() + title[1:],
        "address": street,
        "city": city,
        "province": PROVINCES.get(str(p.get("StateOrProvince") or "").lower(), p.get("StateOrProvince") or "ON"),
        "price": money(first(p.get("ListPrice"), p.get("TotalActualRent"), p.get("LeaseAmount"))),
        "beds": beds,
        "baths": baths,
        "parking": num(first(p.get("ParkingTotal"), p.get("CoveredSpaces"))),
        "sqft": str(int(float(sqft))) if isinstance(sqft, (int, float)) and sqft > 0 else (str(sqft) if sqft else ""),
        "mlsNumber": mls,
        "photos": photos(p),
        "featured": False,
        "goodFor": [],
        "summary": (p.get("PublicRemarks") or "").strip(),
        "highlights": [],
        "realtorUrl": first(p.get("ListingURL"), "https://www.realtor.ca/") or "",
        "listingOffice": first(office.get("OfficeName"), p.get("ListOfficeName"), "") or "",
        "listingAgent": first(agent_name, p.get("ListAgentFullName"), "") or "",
        "listingAgentTitle": first(agent.get("JobTitle"), agent.get("MemberDesignation"), "") or "",
        "updated": first(p.get("ModificationTimestamp"), "") or "",
    }


# ---------------------------------------------------------------- output
def write(listings, source):
    data = {
        "syncedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "listings": listings,
    }
    head = ("/* GB Homes: listings copied from the MLS(R) by tools/sync_mls.py.\n"
            "   This file is rewritten automatically. Do not edit it by hand:\n"
            "   your changes would be lost at the next sync. */\n")
    body = json.dumps(data, ensure_ascii=False, indent=1)
    new = head + "window.GB_MLS = " + body + ";\n"
    old = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""

    def strip(s):  # ignore the timestamp when deciding whether anything changed
        return "\n".join(l for l in s.splitlines() if '"syncedAt"' not in l)
    if strip(old) == strip(new):
        print("MLS sync: no changes (%d listings)." % len(listings))
        return False
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(new)
    print("MLS sync: wrote %d listings to js/mls-listings.js" % len(listings))
    return True


SAMPLE = {
    "ListingKey": "27000001", "ListingId": "E9999999", "StandardStatus": "Active",
    "ListPrice": 879000, "UnparsedAddress": "123 Sample Crescent", "City": "Pickering",
    "StateOrProvince": "Ontario", "BedroomsTotal": 3, "BathroomsTotalInteger": 3, "ParkingTotal": 2,
    "PropertySubType": "Single Family", "StructureType": ["House"], "ArchitecturalStyle": ["Semi-detached"],
    "PublicRemarks": "Sample listing used to test the MLS sync. Not a real property.",
    "ListingURL": "https://www.realtor.ca/", "ListOfficeKey": "1", "ListAgentKey": "1",
    "Media": [{"MediaURL": "assets/listings/placeholder.svg", "Order": 0, "MediaCategory": "Property Photo"}],
}


def main():
    if "--sample" in sys.argv:
        l = to_listing(SAMPLE, {"MemberFirstName": "Sample", "MemberLastName": "Agent"},
                       {"OfficeName": "Sample Realty Inc., Brokerage"})
        print(json.dumps(l, indent=1))
        return
    cid, secret = os.environ.get("DDF_CLIENT_ID"), os.environ.get("DDF_CLIENT_SECRET")
    if not cid or not secret:
        print("MLS sync: DDF_CLIENT_ID / DDF_CLIENT_SECRET not set yet, so nothing to do. "
              "See docs/MLS-SETUP.md.")
        return
    flt = (os.environ.get("MLS_FILTER") or "").strip()
    limit = int(os.environ.get("MLS_MAX") or 200)
    token = get_token(cid, secret)
    rows = fetch_all(token, flt, limit)
    cache, out = {}, []
    for p in rows:
        agent = lookup(token, "Member", p.get("ListAgentKey"), cache)
        office = lookup(token, "Office", p.get("ListOfficeKey"), cache)
        l = to_listing(p, agent, office)
        if l:
            out.append(l)
    out.sort(key=lambda l: l.get("updated") or "", reverse=True)
    write(out, "CREA DDF")


if __name__ == "__main__":
    main()
