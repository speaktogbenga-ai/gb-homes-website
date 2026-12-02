# Connecting the Listings page to the MLS®

The Listings page can now show MLS® listings automatically. The website is
ready; it only needs a "data feed" key from CREA (the people behind
REALTOR.ca). Until that key is added, the page works exactly as before.

## How it works (in plain words)

1. CREA gives you a free data feed of listings, called the **DDF®**.
2. Every 6 hours, GitHub runs a small program (`tools/sync_mls.py`) that
   downloads your listings from that feed and saves them into the website
   (`js/mls-listings.js`).
3. The Listings page shows them next to any homes you add by hand. New listings
   appear and sold or expired ones disappear on their own.

Your secret key is stored in GitHub's locked "Secrets" area. It is never put in
the website's files, so visitors can't see it.

## Step 1: Ask for the feed (you)

1. Sign in to **REALTOR Link®** (realtorlink.ca) with your usual board login.
2. Look for **DDF®** (Data Distribution Facility), or go to
   <https://ddf.realtor.ca/>. Register a new data feed for your own website,
   `gbluxuryhomes.ca`.
   - Choose a feed of **your own listings**. If you also want your brokerage's
     listings, ask for those too. Your broker of record at Real City Realty may
     need to approve it.
   - Pick the **Web API** option if you're asked how the data is delivered.
   - Put `realtorgbh@gmail.com` as the technical contact. CREA emails the keys
     there.
3. If you get stuck, CREA's DDF® support is at <https://support.crea.ca/DDF/Contact>.

When it's approved, you'll get a **Client ID** and a **Client Secret**. Don't
email or text the secret to anyone. Paste it straight into GitHub (Step 2).

## Step 2: Add the keys to GitHub (you, about 2 minutes)

1. Open <https://github.com/speaktogbenga-ai/gb-homes-website/settings/secrets/actions>.
2. Click **New repository secret**. Name: `DDF_CLIENT_ID`. Value: your Client ID. Save.
3. Click **New repository secret** again. Name: `DDF_CLIENT_SECRET`. Value: your Client Secret. Save.
4. Open the **Actions** tab, choose **Sync MLS listings**, and click **Run workflow**.
   After about a minute your listings show on gbluxuryhomes.ca/listings.html
   (allow up to 10 minutes for the site to refresh).

### Optional: only show some listings

If the feed gives you more listings than you want, add a **variable** (same
settings page, **Variables** tab) called `MLS_FILTER`, for example:

- `ListAgentKey eq '1234567'` for only your listings (your agent ID from the feed)
- `ListOfficeKey eq '12345'` for only Real City Realty's listings

`MLS_MAX` (default 200) caps how many listings are kept.

## What the page shows for MLS® listings

CREA's rules for websites are built in:

- the listing brokerage on every card, and the listing brokerage and agent in
  the details pop-up;
- a **View on REALTOR.ca** button and a **Powered by REALTOR.ca** mark;
- the REALTOR®, MLS® and DDF® trademark notice under the listings;
- a refresh every 6 hours (CREA requires at least once a day), with listings
  that left the feed removed.

CREA may also ask websites to use its official "Powered by REALTOR.ca" badge
image and to send enquiries on other agents' listings through its lead form.
Their approval email will say what applies to your feed; we can add those then.

## Your own listings and the MLS® together

- Homes you add in `js/listings-data.js` (or the Supabase listings table) still
  show first.
- If you give one of your homes its **MLS® number**, the site matches it with
  the MLS® copy. Your own wording and photos win; the MLS® fills in anything you
  left blank (price, photos, bedrooms and so on).

## Optional: search every home in the GTA

The DDF® feed is best for your own (and your brokerage's) listings. If you
later want visitors to search **all** homes for sale in the GTA, that comes from
an IDX search service approved by TRREB/PropTx (many charge a monthly fee). If
the provider gives you a link to a search page that can be shown inside another
website, paste it into `mlsSearchUrl` in `js/config.js` and a "Search every
home for sale" section appears on the Listings page.

## For a developer

- Sync script: `tools/sync_mls.py` (Python 3, no extra packages). Signs in with
  OAuth client credentials at `https://identity.crea.ca/connect/token` (scope
  `DDFApi_Read`) and reads `https://ddfapi.realtor.ca/odata/v1/Property`, plus
  `Member` and `Office` for the listing agent and brokerage names. Override with
  `DDF_TOKEN_URL` / `DDF_API_URL` if CREA's addresses differ for your feed.
- Test the field mapping without keys: `python3 tools/sync_mls.py --sample`.
- Schedule: `.github/workflows/sync-mls.yml` (every 6 hours, or run by hand).
