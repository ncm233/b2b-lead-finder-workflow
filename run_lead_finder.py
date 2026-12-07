"""Portable B2B Lead Finder: Google Maps/Search -> Website & Socials Crawl -> Decision Maker -> BetterContact -> Excel."""

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import requests
from bs4 import BeautifulSoup

from config import OUTPUT_DIR, extract_domain, get_bettercontact_key, get_serper_key, resolve_website_url

BC_API_BASE = "https://app.bettercontact.rocks/api/v2"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

EXCLUDED_DOMAINS = (
    "google.com", "linkedin.com", "facebook.com", "youtube.com", "wikipedia.org",
    "thomasnet.com", "yelp.com", "yellowpages.com", "kompass.com", "europages.com",
    "bloomberg.com", "crunchbase.com", "zoominfo.com", "dnb.com", "glassdoor.com", "indeed.com",
)
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
IGNORED_EMAIL_DOMAINS = (
    "example.com", "sentry.io", "wixpress.com", "w3.org", "schema.org",
    "googleapis.com", "google.com", "facebook.com", "linkedin.com", "yourdomain.com",
)
IGNORED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js", ".woff")
SOCIAL_DOMAINS = (
    "linkedin.com/company/", "facebook.com/", "instagram.com/",
    "youtube.com/", "twitter.com/", "x.com/",
)
INQUIRY_KEYWORDS = ("contact", "request-quote", "quote", "rfq", "inquiry", "kontakt", "anfrage")
SITE_PERSON_RE = re.compile(
    r"(?:Geschäftsführer|Managing Director|CEO|Founder|Head of Procurement|Purchasing Manager)\s*[:\-–]\s*([A-ZÄÖÜ][a-zäöüß]+\s+[A-ZÄÖÜ][a-zäöüß]+)"
)


def infer_gl(region: str) -> str:
    """Infer Google country code (gl) from region string."""
    low = region.lower()
    mapping = {
        "germany": "de", "munich": "de", "stuttgart": "de", "berlin": "de", "frankfurt": "de",
        "uk": "uk", "united kingdom": "uk", "london": "uk", "manchester": "uk",
        "france": "fr", "paris": "fr", "italy": "it", "milan": "it", "spain": "es",
        "canada": "ca", "toronto": "ca", "australia": "au", "netherlands": "nl",
    }
    for k, v in mapping.items():
        if k in low:
            return v
    return "us"


def serper_post(endpoint: str, payload: dict, api_key: str) -> dict:
    resp = requests.post(
        f"https://google.serper.dev/{endpoint}",
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def discover_companies(regions: list[str], keywords: list[str], max_companies: int, serper_key: str) -> list[dict]:
    """Stage 1A: Cross-query Serper /places (regions x keywords) and resolve unique company domains."""
    raw_places: list[dict] = []
    for reg in regions:
        gl = infer_gl(reg)
        for kw in keywords:
            q_str = f"{kw} {reg}"
            print(f"[1A Maps] {q_str}")
            data = serper_post("places", {"q": q_str, "gl": gl, "hl": "en"}, serper_key)
            for p in data.get("places", []):
                if p.get("website"):
                    raw_places.append({**p, "region": reg})

    def _resolve(p: dict) -> dict | None:
        final_url = resolve_website_url(p.get("website", ""))
        domain = extract_domain(final_url)
        if not domain or "." not in domain or any(bad in domain for bad in EXCLUDED_DOMAINS):
            return None
        return {
            "company_name": p.get("title", "").strip(),
            "domain": domain,
            "website": final_url,
            "category": p.get("category", "").strip(),
            "address": p.get("address", "").strip(),
            "phone": p.get("phoneNumber", "").strip(),
            "region": p.get("region", ""),
        }

    unique: list[dict] = []
    seen: set[str] = set()
    with ThreadPoolExecutor(max_workers=10) as pool:
        for fut in as_completed([pool.submit(_resolve, p) for p in raw_places]):
            rec = fut.result()
            if rec and rec["domain"] not in seen:
                seen.add(rec["domain"])
                unique.append(rec)
                if len(unique) >= max_companies:
                    break
    return unique


def crawl_website(company: dict) -> dict:
    """Stage 1B-1: Crawl homepage & contact/about/impressum for emails, inquiry URLs, socials, and summary."""
    base_url = f"https://{company['domain']}"
    emails: set[str] = set()
    inquiry_urls: set[str] = set()
    socials: set[str] = set()
    summary = ""
    site_person = ""

    paths = ["/", "/about", "/about-us", "/products", "/contact", "/contact-us", "/request-quote", "/kontakt", "/team", "/leadership", "/impressum"]
    for idx, path in enumerate(paths):
        try:
            r = requests.get(urljoin(base_url, path), headers=HEADERS, timeout=6, allow_redirects=True)
            if r.status_code >= 400 or "text/html" not in r.headers.get("Content-Type", ""):
                continue
            for m in EMAIL_RE.findall(r.text):
                em = m.lower().strip(".,;:\"'<>")
                if not any(em.endswith(ext) for ext in IGNORED_EXTENSIONS):
                    if not any(bad in em.split("@", 1)[-1] for bad in IGNORED_EMAIL_DOMAINS):
                        emails.add(em)

            soup = BeautifulSoup(r.text, "html.parser")
            if any(kw in r.url.lower() for kw in INQUIRY_KEYWORDS) and soup.find("form"):
                inquiry_urls.add(r.url.split("#")[0].rstrip("/"))

            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                    continue
                full_url = urljoin(base_url, href)
                low = full_url.lower()
                if any(sd in low for sd in SOCIAL_DOMAINS) and not any(s in low for s in ("/share", "sharer.php", "sharearticle", "/intent/")):
                    socials.add(full_url.split("?")[0].rstrip("/"))
                elif company["domain"] in low and any(kw in low for kw in INQUIRY_KEYWORDS) and "share" not in low:
                    inquiry_urls.add(full_url.split("#")[0].rstrip("/"))

            if idx == 0 or not summary:
                parts = []
                if soup.title and soup.title.string:
                    parts.append(" ".join(soup.title.string.split()))
                meta = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
                if meta and meta.get("content"):
                    parts.append(" ".join(meta["content"].split()))
                summary = " | ".join(dict.fromkeys(parts))[:350]

            if not site_person and path in ("/team", "/leadership", "/impressum", "/about", "/about-us"):
                m = SITE_PERSON_RE.search(soup.get_text(" ", strip=True))
                if m:
                    site_person = m.group(1).strip()
        except requests.RequestException:
            continue

    return {
        **company,
        "public_emails": "; ".join(sorted(emails)),
        "inquiry_form_urls": "; ".join(sorted(inquiry_urls)[:3]),
        "company_socials": "; ".join(sorted(socials)),
        "company_summary": summary,
        "site_person": site_person,
    }


def parse_linkedin_title(title: str) -> tuple[str, str, str]:
    clean = re.sub(r"\s*[\|\-–]\s*LinkedIn.*$", "", title, flags=re.I).strip()
    parts = re.split(r"\s+[\-–]\s+", clean)
    if not parts:
        return "", "", ""
    name_part = re.sub(r",.*$", "", parts[0]).strip()
    name_part = re.sub(r"^(Dr\.|Prof\.|Ing\.)\s+", "", name_part, flags=re.I).strip()
    tokens = name_part.split()
    if len(tokens) < 2 or len(tokens) > 4:
        return "", "", ""
    return tokens[0], tokens[-1], (parts[1].strip() if len(parts) > 1 else "Decision Maker")


def find_decision_maker(row: dict, serper_key: str) -> dict:
    """Stage 1B-2: Resolve decision maker from website or public LinkedIn search title."""
    if row.get("site_person"):
        tokens = row["site_person"].split()
        if len(tokens) >= 2:
            return {
                "first_name": tokens[0],
                "last_name": tokens[-1],
                "job_title": "Leadership / Website",
                "linkedin_url": "",
                "person_snippet": f"{row['site_person']}（官网管理层/Impressum 列明）",
            }

    short_name = re.sub(r"\b(GmbH|SE|AG|Inc\.?|LLC|Ltd\.?|Corp\.?|Co\.?)\b", "", row["company_name"], flags=re.I).strip(" ,.-")
    query = f'site:linkedin.com/in "{short_name}" ("Purchasing" OR "Procurement" OR "Supply Chain" OR "Engineering" OR "Founder" OR "CEO")'
    try:
        data = serper_post("search", {"q": query, "num": 5, "hl": "en"}, serper_key)
        for item in data.get("organic", []):
            link = item.get("link", "")
            title = item.get("title", "")
            if "linkedin.com/in/" not in link:
                continue
            fn, ln, role = parse_linkedin_title(title)
            if fn and ln:
                snippet = item.get("snippet", "")
                return {
                    "first_name": fn,
                    "last_name": ln,
                    "job_title": role,
                    "linkedin_url": link,
                    "person_snippet": f"{fn} {ln} | {role} | {snippet[:180]}",
                }
    except requests.RequestException:
        pass
    return {"first_name": "", "last_name": "", "job_title": "", "linkedin_url": "", "person_snippet": ""}


def enrich_via_bettercontact(leads: list[dict], bc_key: str) -> list[dict]:
    """Stage 3: Submit batch to BetterContact API v2 and poll until terminated."""
    if not leads:
        return []
    payload_data = []
    for r in leads:
        item = {
            "first_name": r["first_name"],
            "last_name": r["last_name"],
            "company": r["company_name"],
            "company_domain": r["domain"],
        }
        if r.get("linkedin_url"):
            item["linkedin_url"] = r["linkedin_url"]
        payload_data.append(item)

    resp = requests.post(
        f"{BC_API_BASE}/async",
        headers={"X-API-Key": bc_key, "Content-Type": "application/json"},
        json={"data": payload_data, "enrich_email_address": True, "enrich_phone_number": False},
        timeout=30,
    )
    resp.raise_for_status()
    req_id = resp.json().get("id")
    print(f"[3 BetterContact] Batch {req_id} created ({len(leads)} leads). Polling...")

    for _ in range(35):
        time.sleep(6)
        st = requests.get(f"{BC_API_BASE}/async/{req_id}", headers={"X-API-Key": bc_key}, timeout=20).json()
        if st.get("status") == "terminated":
            print(f"[3 BetterContact] Finished: credits_consumed={st.get('credits_consumed')}, credits_left={st.get('credits_left')}")
            return st.get("data", [])
    raise TimeoutError(f"BetterContact batch {req_id} timed out.")


def export_excel(rows: list[dict], out_path: Path) -> None:
    """Export final leads to a formatted .xlsx file with exact required Chinese headers."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "B2B潜在客户清单"

    headers = [
        "公司名",
        "在线询盘表单 URL",
        "企业官方社媒主页",
        "官网邮箱",
        "关键负责人邮箱（状态）",
        "公司官方电话",
        "公司背调",
        "负责人背调",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for r in rows:
        ws.append([r.get(h, "") for h in headers])

    widths = [28, 36, 40, 28, 34, 18, 48, 48]
    for idx, w in enumerate(widths, start=1):
        col_letter = openpyxl.utils.get_column_letter(idx)
        ws.column_dimensions[col_letter].width = w

    for row_cells in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for c in row_cells:
            c.alignment = Alignment(vertical="top", wrap_text=True)

    ws.freeze_panes = "A2"
    wb.save(out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Portable B2B Lead Finder Workflow.")
    parser.add_argument("--regions", required=True, help="Comma-separated target cities/countries, e.g. 'Munich Germany,Chicago USA'")
    parser.add_argument("--keywords", required=True, help="Comma-separated English industry keywords")
    parser.add_argument("--target-emails", type=int, default=10, help="Target number of leads to enrich via BetterContact")
    parser.add_argument("--max-companies", type=int, default=0, help="Max companies to discover (default: max(target_emails*2, 15))")
    parser.add_argument("--skip-enrich", action="store_true", help="Skip BetterContact API call (0 credits)")
    parser.add_argument("--output-xlsx", default="", help="Custom output Excel path")
    args = parser.parse_args()

    regions = [x.strip() for x in args.regions.split(",") if x.strip()]
    keywords = [x.strip() for x in args.keywords.split(",") if x.strip()]
    max_comp = args.max_companies or max(args.target_emails * 2, 15)

    serper_key = get_serper_key()
    companies = discover_companies(regions, keywords, max_comp, serper_key)
    print(f"[1A] Discovered {len(companies)} unique companies.")

    with ThreadPoolExecutor(max_workers=10) as pool:
        crawled = list(pool.map(crawl_website, companies))

    enriched_candidates = []
    for row in crawled:
        person = find_decision_maker(row, serper_key)
        enriched_candidates.append({**row, **person})

    with_person = [r for r in enriched_candidates if r.get("first_name") and r.get("last_name")]
    to_bc = with_person[: args.target_emails]

    bc_map: dict[str, tuple[str, str]] = {}
    if not args.skip_enrich and to_bc:
        bc_key = get_bettercontact_key()
        bc_results = enrich_via_bettercontact(to_bc, bc_key)
        for orig, bc in zip(to_bc, bc_results):
            email = bc.get("contact_email_address") or ""
            status = bc.get("contact_email_address_status") or ""
            key = f"{orig['domain']}|{orig['first_name']}|{orig['last_name']}"
            bc_map[key] = (email, status)

    final_rows = []
    for r in enriched_candidates:
        key = f"{r['domain']}|{r.get('first_name','')}|{r.get('last_name','')}"
        email, status = bc_map.get(key, ("", ""))
        email_col = f"{email} ({status})" if email else ("未查/未命中" if not args.skip_enrich else "待查询")
        comp_bg = f"行业: {r.get('category','')} | 地址: {r.get('address','')} | 简介: {r.get('company_summary','')}"
        person_bg = r.get("person_snippet") or "暂未检索到公开负责人履历"
        if r.get("linkedin_url"):
            person_bg += f" | LinkedIn: {r['linkedin_url']}"

        final_rows.append(
            {
                "公司名": r["company_name"],
                "在线询盘表单 URL": r.get("inquiry_form_urls") or "—",
                "企业官方社媒主页": r.get("company_socials") or "—",
                "官网邮箱": r.get("public_emails") or "—",
                "关键负责人邮箱（状态）": email_col,
                "公司官方电话": r.get("phone") or "—",
                "公司背调": comp_bg,
                "负责人背调": person_bg,
            }
        )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    xlsx_path = Path(args.output_xlsx) if args.output_xlsx else (OUTPUT_DIR / f"B2B_Leads_{stamp}.xlsx")
    export_excel(final_rows, xlsx_path)
    (OUTPUT_DIR / "latest_leads.json").write_text(json.dumps(final_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Exported {len(final_rows)} leads to {xlsx_path}")


if __name__ == "__main__":
    main()
