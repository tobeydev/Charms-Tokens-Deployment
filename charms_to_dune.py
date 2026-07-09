"""
charms_to_dune.py

Fetches all Charms character markets from the API and uploads them
to Dune using the /v1/uploads/csv endpoint (auto-infers schema,
overwrites on every run = always fresh data).

Requirements:
    pip install requests

Usage (PowerShell on Windows):
    $env:DUNE_API_KEY="your_key_here"
    $env:DUNE_NAMESPACE="your_dune_username"
    python charms_to_dune.py

Your Dune table will be queryable as:
    dune.your_dune_username.charms_tokens
"""

import requests
import time
import csv
import io
import os
import json
from datetime import datetime

# ─── CONFIG ───────────────────────────────────────────────────────────────────

DUNE_API_KEY   = os.environ.get("DUNE_API_KEY",   "YOUR_DUNE_API_KEY_HERE")
DUNE_NAMESPACE = os.environ.get("DUNE_NAMESPACE", "YOUR_DUNE_USERNAME_HERE")
TABLE_NAME     = "charms_tokens"

CHARMS_API_URL = "https://api.charms.ai/api/tokens/charms"

# ─── FIELDS ───────────────────────────────────────────────────────────────────

FIELDS = [
    "contractAddress",
    "chain",
    "name",
    "symbol",
    "decimals",
    "launchedAt",
    "url",
    "priceUsd",
    "marketCapUsd",
    "circulatingMarketCapUsd",
    "change24hPercent",
    "volume24hUsd",
    "holders",
    "totalSupply",
    "slug",
    "avatarUrl",
    "isVerified",
    "totalChats",
    "creator_username",
    "creator_isVerified",
    "creator_xHandle",
    "creator_xUrl",
    "creator_profileUrl",
    "snapshot_time",
]

# ─── HELPERS ──────────────────────────────────────────────────────────────────

def flatten(token: dict, snapshot_time: str) -> dict:
    creator = token.get("creator") or {}
    return {
        "contractAddress":         token.get("contractAddress"),
        "chain":                   token.get("chain"),
        "name":                    token.get("name"),
        "symbol":                  token.get("symbol"),
        "decimals":                token.get("decimals"),
        "launchedAt":              token.get("launchedAt"),
        "url":                     token.get("url"),
        "priceUsd":                token.get("priceUsd"),
        "marketCapUsd":            token.get("marketCapUsd"),
        "circulatingMarketCapUsd": token.get("circulatingMarketCapUsd"),
        "change24hPercent":        token.get("change24hPercent"),
        "volume24hUsd":            token.get("volume24hUsd"),
        "holders":                 token.get("holders"),
        "totalSupply":             token.get("totalSupply"),
        "slug":                    token.get("slug"),
        "avatarUrl":               token.get("avatarUrl"),
        "isVerified":              token.get("isVerified"),
        "totalChats":              token.get("totalChats"),
        "creator_username":        creator.get("username"),
        "creator_isVerified":      creator.get("isVerified"),
        "creator_xHandle":         creator.get("xHandle"),
        "creator_xUrl":            creator.get("xUrl"),
        "creator_profileUrl":      creator.get("profileUrl"),
        "snapshot_time":           snapshot_time,
    }

# ─── STEP 1: FETCH FROM CHARMS API ────────────────────────────────────────────

def fetch_all_tokens() -> list:
    all_tokens = []
    cursor = None
    page = 1

    print("[1/2] Fetching Charms API...")

    while True:
        params = {"limit": 100}
        if cursor:
            params["cursor"] = cursor

        try:
            resp = requests.get(CHARMS_API_URL, params=params, timeout=15)
        except requests.exceptions.RequestException as e:
            print(f"  Network error on page {page}: {e}. Retrying in 5s...")
            time.sleep(5)
            continue

        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", 20))
            print(f"  Rate limited on page {page}. Waiting {wait}s...")
            time.sleep(wait)
            continue

        if resp.status_code != 200:
            print(f"  Unexpected status {resp.status_code} on page {page}. Stopping.")
            break

        data = resp.json()
        tokens = data.get("tokens", [])
        pagination = data.get("pagination", {})

        all_tokens.extend(tokens)
        print(f"  Page {page:>4} | +{len(tokens):>3} | Total: {len(all_tokens):>6}")

        if not pagination.get("hasMore"):
            break

        cursor = pagination.get("nextCursor")
        if not cursor:
            break

        page += 1
        time.sleep(0.5)

    print(f"  Fetched {len(all_tokens)} total character markets.\n")
    return all_tokens

# ─── STEP 2: CONVERT TO CSV STRING ────────────────────────────────────────────

def tokens_to_csv(tokens: list, snapshot_time: str) -> str:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for token in tokens:
        writer.writerow(flatten(token, snapshot_time))
    return output.getvalue()

# ─── STEP 3: UPLOAD TO DUNE ───────────────────────────────────────────────────

def upload_to_dune(csv_content: str, snapshot_time: str) -> bool:
    """
    Uses Dune's /v1/uploads/csv endpoint.
    - Auto-infers schema from CSV headers
    - If table already exists: OVERWRITES it completely (full refresh)
    - Table is queryable as: dune.<DUNE_NAMESPACE>.<TABLE_NAME>
    """
    print(f"[2/2] Uploading to Dune as 'dune.{DUNE_NAMESPACE}.{TABLE_NAME}'...")

    url = "https://api.dune.com/api/v1/uploads/csv"

    headers = {
        "X-Dune-Api-Key": DUNE_API_KEY,
        "Content-Type": "application/json",
    }

    payload = {
        "table_name":  TABLE_NAME,
        "description": (
            f"Charms AI character market snapshot. "
            f"Auto-refreshed daily. Last update: {snapshot_time}"
        ),
        "is_private":  False,
        "data":        csv_content,
    }

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=300)
    except requests.exceptions.RequestException as e:
        print(f"  Upload failed (network error): {e}")
        return False

    print(f"  HTTP {resp.status_code}")

    if resp.status_code == 200:
        result = resp.json()
        print(f"  ✅ Upload successful!")
        print(f"  Table: {result.get('full_name', f'dune.{DUNE_NAMESPACE}.{TABLE_NAME}')}")
        print(f"  Query it in Dune SQL as:")
        print(f"    SELECT * FROM dune.{DUNE_NAMESPACE}.{TABLE_NAME} LIMIT 10")
        return True
    else:
        print(f"  ❌ Upload failed.")
        print(f"  Response: {resp.text[:1000]}")
        return False

# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    snapshot_time = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"=== Charms → Dune | {snapshot_time} ===\n")

    # Guard: catch unfilled placeholders
    if DUNE_API_KEY == "YOUR_DUNE_API_KEY_HERE":
        print("ERROR: DUNE_API_KEY not set.")
        print("  PowerShell: $env:DUNE_API_KEY=\"your_key_here\"")
        return

    if DUNE_NAMESPACE == "YOUR_DUNE_USERNAME_HERE":
        print("ERROR: DUNE_NAMESPACE not set.")
        print("  PowerShell: $env:DUNE_NAMESPACE=\"your_dune_username\"")
        return

    print(f"  API key : {DUNE_API_KEY[:6]}...{DUNE_API_KEY[-4:]}  (confirmed received)")
    print(f"  Namespace: {DUNE_NAMESPACE}\n")

    # Fetch
    tokens = fetch_all_tokens()
    if not tokens:
        print("No tokens fetched. Aborting.")
        return

    # Save local backup (useful for debugging and re-uploads without re-fetching)
    backup_path = f"charms_backup_{snapshot_time[:10]}.json"
    with open(backup_path, "w", encoding="utf-8") as f:
        json.dump(tokens, f, default=str)
    print(f"  Local backup → {backup_path}\n")

    # Convert to CSV
    csv_content = tokens_to_csv(tokens, snapshot_time)
    print(f"  CSV size: {len(csv_content) / 1024:.1f} KB\n")

    # Upload
    success = upload_to_dune(csv_content, snapshot_time)

    if success:
        print(f"\n=== Done. {len(tokens)} rows uploaded to dune.{DUNE_NAMESPACE}.{TABLE_NAME} ===")
    else:
        print(f"\n=== Upload failed. Local backup still saved at {backup_path} ===")

if __name__ == "__main__":
    main()