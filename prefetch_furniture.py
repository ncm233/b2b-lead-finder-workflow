"""Pre-fetch real Furniture & Home Decor buyers across EU/US hubs into output/leads_cache.json."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from config import OUTPUT_DIR, get_bettercontact_key, get_serper_key
from run_lead_finder import BC_API_BASE, crawl_website, discover_companies
from web_app import find_decision_maker_custom

BATCHES = [
    ("High Point NC USA", "美国高点/北卡", "solid wood furniture wholesaler, living room furniture store", "实木家具, 客厅家具"),
    ("Los Angeles USA", "美国洛杉矶", "home decor store, outdoor patio furniture retailer", "家居装饰, 户外家具"),
    ("Cologne Germany", "德国科隆", "furniture wholesaler, kitchen cabinet showroom", "实木家具, 定制橱柜"),
    ("London UK", "英国伦敦", "home decor store, decorative lighting store", "家居装饰, 家居照明"),
]


def main() -> None:
    serper_key = get_serper_key()
    bc_key = get_bettercontact_key()
    all_candidates = []

    for reg_en, reg_cn, kw_en, kw_cn in BATCHES:
        comps = discover_companies([reg_en], [k.strip() for k in kw_en.split(",")], 5, serper_key)
        with ThreadPoolExecutor(max_workers=8) as pool:
            crawled = list(pool.map(crawl_website, comps))
        for c in crawled:
            person = find_decision_maker_custom(c, serper_key, ["Buyer", "Purchasing", "Procurement", "Founder", "Owner"])
            all_candidates.append({**c, **person, "industry_tag": kw_cn, "region_tag": reg_cn})

    # Deduplicate by domain
    seen = set()
    unique = []
    for c in all_candidates:
        if c["domain"] not in seen:
            seen.add(c["domain"])
            unique.append(c)

    with_person = [r for r in unique if r.get("first_name") and r.get("last_name")][:10]
    print(f"Discovered {len(unique)} unique furniture/home companies, enriching {len(with_person)} decision makers...")

    bc_map = {}
    if with_person:
        payload = [
            {
                "first_name": r["first_name"],
                "last_name": r["last_name"],
                "company": r["company_name"],
                "company_domain": r["domain"],
                **({"linkedin_url": r["linkedin_url"]} if r.get("linkedin_url") else {}),
            }
            for r in with_person
        ]
        resp = requests.post(
            f"{BC_API_BASE}/async",
            headers={"X-API-Key": bc_key, "Content-Type": "application/json"},
            json={"data": payload, "enrich_email_address": True, "enrich_phone_number": False},
            timeout=30,
        )
        resp.raise_for_status()
        req_id = resp.json()["id"]
        print(f"BetterContact batch {req_id} created, polling...")
        for _ in range(35):
            time.sleep(5)
            st = requests.get(f"{BC_API_BASE}/async/{req_id}", headers={"X-API-Key": bc_key}, timeout=20).json()
            if st.get("status") == "terminated":
                print(f"BetterContact finished: consumed={st.get('credits_consumed')}, left={st.get('credits_left')}")
                for orig, bc in zip(with_person, st.get("data", [])):
                    bc_map[orig["domain"]] = (
                        bc.get("contact_email_address") or "",
                        bc.get("contact_email_address_status") or "",
                    )
                break

    cache_items = []
    for r in unique:
        email, status = bc_map.get(r["domain"], ("", ""))
        email_col = f"{email} ({status})" if email else "未命中（未扣费）"
        summary_txt = r.get("company_summary") or "官网未提供公开文字摘要"
        comp_bg = (
            f"【官网域名】{r['domain']} | 【分类】{r.get('category') or '家具/家居'} | "
            f"【地区】{r.get('address') or r.get('region')} | 【业务简介】{summary_txt}"
        )
        person_bg = r.get("person_snippet") or "暂未检索到公开负责人信息（建议通过官网邮箱或询盘表单触达）"
        if r.get("linkedin_url") and "LinkedIn:" not in person_bg:
            person_bg += f" | LinkedIn: {r['linkedin_url']}"

        cache_items.append(
            {
                "industry_tag": r["industry_tag"],
                "region_tag": r["region_tag"],
                "row": {
                    "公司名": r["company_name"],
                    "在线询盘表单 URL": r.get("inquiry_form_urls") or "—",
                    "企业官方社媒主页": r.get("company_socials") or "—",
                    "官网邮箱": r.get("public_emails") or "—",
                    "关键负责人邮箱（状态）": email_col,
                    "公司官方电话": r.get("phone") or "—",
                    "公司背调": comp_bg,
                    "负责人背调": person_bg,
                },
            }
        )

    out_path = OUTPUT_DIR / "leads_cache.json"
    out_path.write_text(json.dumps(cache_items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(cache_items)} pre-fetched furniture/home leads to {out_path}")


if __name__ == "__main__":
    main()
