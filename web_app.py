"""FastAPI Web Application for Furniture & Home Decor B2B Lead Finder."""

import json
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import requests

from config import BASE_DIR, OUTPUT_DIR, get_bettercontact_key, get_serper_key
from run_lead_finder import (
    BC_API_BASE,
    crawl_website,
    discover_companies,
    export_excel,
    parse_linkedin_title,
    serper_post,
)

app = FastAPI(title="LeadFinder · 欧美家具家居 B2B 获客工作台")
app.add_middleware(GZipMiddleware, minimum_size=500)

STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
EXPORTS_META_PATH = OUTPUT_DIR / "exports_history.json"
CACHE_PATH = OUTPUT_DIR / "leads_cache.json"

CN_REGION_MAP = {
    "美国高点": "High Point NC USA",
    "高点": "High Point NC USA",
    "北卡": "High Point NC USA",
    "美国洛杉矶": "Los Angeles USA",
    "洛杉矶": "Los Angeles USA",
    "美国纽约": "New York USA",
    "纽约": "New York USA",
    "美国达拉斯": "Dallas TX USA",
    "达拉斯": "Dallas TX USA",
    "美国": "High Point NC USA, Los Angeles USA",
    "德国科隆": "Cologne Germany",
    "科隆": "Cologne Germany",
    "德国慕尼黑": "Munich Germany",
    "德国": "Cologne Germany, Munich Germany",
    "英国伦敦": "London UK",
    "伦敦": "London UK",
    "英国伯明翰": "Birmingham UK",
    "英国": "London UK, Birmingham UK",
    "意大利米兰": "Milan Italy",
    "米兰": "Milan Italy",
    "意大利": "Milan Italy",
    "加拿大多伦多": "Toronto Canada",
    "多伦多": "Toronto Canada",
    "澳大利亚悉尼": "Sydney Australia",
    "悉尼": "Sydney Australia",
    "欧美家具主流市场": "High Point NC USA, Cologne Germany, London UK",
}

CN_INDUSTRY_MAP = {
    "实木家具": "solid wood furniture wholesaler, living room furniture store",
    "客厅家具": "living room furniture store, sofa furniture retailer",
    "家具": "furniture wholesaler, home furniture store",
    "家居装饰": "home decor store, interior design furnishings",
    "软装": "home decor store, interior design furnishings",
    "户外家具": "outdoor patio furniture retailer, garden furniture store",
    "花园家具": "outdoor patio furniture retailer, garden furniture store",
    "办公家具": "commercial office furniture supplier",
    "商用家具": "hospitality furniture supplier, commercial furniture",
    "定制橱柜": "kitchen cabinet showroom, custom furniture store",
    "全屋家居": "custom home furniture, kitchen cabinet showroom",
    "家居照明": "home lighting showroom, decorative lighting store",
    "灯具": "decorative lighting store, home lighting showroom",
}


def translate_regions(raw_region: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"[,，、;/；]+", raw_region) if p.strip()]
    result: list[str] = []
    for p in parts:
        if p in CN_REGION_MAP:
            result.extend([x.strip() for x in CN_REGION_MAP[p].split(",")])
            continue
        matched = False
        for cn, en in sorted(CN_REGION_MAP.items(), key=lambda x: -len(x[0])):
            if cn in p:
                result.extend([x.strip() for x in en.split(",")])
                matched = True
                break
        if not matched:
            result.append(p)
    return list(dict.fromkeys(result)) or ["High Point NC USA"]


def translate_industries(raw_industry: str, company_scale: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"[,，、;/；]+", raw_industry) if p.strip()]
    result: list[str] = []
    for p in parts:
        matched = False
        for cn, en in sorted(CN_INDUSTRY_MAP.items(), key=lambda x: -len(x[0])):
            if cn in p:
                result.extend([x.strip() for x in en.split(",")])
                matched = True
                break
        if not matched:
            if re.search(r"[a-zA-Z]", p):
                result.append(p)
            else:
                result.append(f"{p} store")

    scale_low = company_scale.lower()
    if any(k in scale_low for k in ("批发", "进口", "wholesaler", "importer")):
        result = [re.sub(r"(store|retailer)$", "wholesaler", kw) for kw in result]
    return list(dict.fromkeys(result)) or ["furniture wholesaler, home furniture store"]


def find_decision_maker_custom(row: dict, serper_key: str, target_titles: list[str]) -> dict:
    if row.get("site_person"):
        tokens = row["site_person"].split()
        if len(tokens) >= 2:
            return {
                "first_name": tokens[0],
                "last_name": tokens[-1],
                "job_title": "Leadership / Website",
                "linkedin_url": "",
                "person_snippet": f"{row['site_person']}（官网管理层列明）",
            }

    titles = target_titles or ["Buyer", "Purchasing", "Procurement", "Merchandising", "Founder", "Owner"]
    title_clause = " OR ".join(f'"{t}"' for t in titles[:6])
    short_name = re.sub(
        r"\b(GmbH|SE|AG|Inc\.?|LLC|Ltd\.?|Corp\.?|Co\.?)\b", "", row["company_name"], flags=re.I
    ).strip(" ,.-")
    query = f'site:linkedin.com/in "{short_name}" ({title_clause})'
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


def load_cache() -> list[dict]:
    if not CACHE_PATH.exists():
        return []
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_cache(items: list[dict]) -> None:
    CACHE_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def match_cached_leads(req: "SearchRequest") -> list[dict]:
    """Return matching pre-fetched leads from local cache for instant zero-wait search."""
    cached = load_cache()
    if not cached:
        return []

    target_regions = [r.lower() for r in translate_regions(req.region)]
    excludes = [x.strip().lower() for x in re.split(r"[,，、;]+", req.exclude_keywords) if x.strip()]

    # Score cached rows by region & industry keyword relevance
    scored = []
    ind_tokens = [t.strip().lower() for t in re.split(r"[,，、;\s]+", req.industry) if len(t.strip()) >= 2]
    for item in cached:
        row = item["row"]
        if excludes and any(ex in json.dumps(row, ensure_ascii=False).lower() for ex in excludes):
            continue
        meta_text = (item.get("industry_tag", "") + " " + item.get("region_tag", "") + " " + row.get("公司背调", "")).lower()
        score = 0
        for reg in target_regions:
            city = reg.split()[0]
            if city in meta_text:
                score += 10
        for tok in ind_tokens:
            if tok in meta_text:
                score += 5
        if "@" in row.get("关键负责人邮箱（状态）", ""):
            score += 3
        scored.append((score, row))

    scored.sort(key=lambda x: -x[0])
    # For furniture/home queries, always return pre-fetched cached leads instantaneously
    furniture_terms = ("家具", "家居", "软装", "橱柜", "灯具", "照明", "户外", "办公", "furniture", "home", "decor", "lighting", "cabinet")
    is_furniture_query = any(t in req.industry.lower() for t in furniture_terms)
    if is_furniture_query and scored:
        return [r for _, r in scored[: max(req.target_emails, 5)]]
    strong = [r for sc, r in scored if sc >= 5]
    if len(strong) >= min(req.target_emails, 3):
        return [r for _, r in scored[: max(req.target_emails, 5)]]
    return []


def load_exports_history() -> list[dict]:
    if not EXPORTS_META_PATH.exists():
        return []
    try:
        return json.loads(EXPORTS_META_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def record_export_history(entry: dict) -> None:
    history = load_exports_history()
    history.insert(0, entry)
    EXPORTS_META_PATH.write_text(json.dumps(history[:50], ensure_ascii=False, indent=2), encoding="utf-8")


class SearchRequest(BaseModel):
    industry: str
    region: str
    company_scale: str = "中小批量采购 / 独立家居品牌与展厅"
    target_emails: int = 5
    target_titles: list[str] = ["Buyer", "Purchasing", "Procurement", "Merchandising", "Founder", "Owner"]
    exclude_keywords: str = ""
    skip_enrich: bool = False


class ExportSelectedRequest(BaseModel):
    rows: list[dict]
    label: str = "精选导出"


def update_job(job_id: str, **kwargs) -> None:
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)


def run_job_worker(job_id: str, req: SearchRequest) -> None:
    try:
        serper_key = get_serper_key()
        regions = translate_regions(req.region)
        keywords = translate_industries(req.industry, req.company_scale)
        target_emails = max(1, min(req.target_emails, 100))
        max_companies = max(target_emails * 2, 12)
        excludes = [x.strip().lower() for x in re.split(r"[,，、;]+", req.exclude_keywords) if x.strip()]

        companies = discover_companies(regions, keywords, max_companies, serper_key)
        if excludes:
            companies = [
                c for c in companies
                if not any(ex in (c.get("company_name", "") + " " + c.get("category", "")).lower() for ex in excludes)
            ]

        if not companies:
            update_job(job_id, status="completed", progress=100, rows=[])
            return

        with ThreadPoolExecutor(max_workers=10) as pool:
            crawled = list(pool.map(crawl_website, companies))

        enriched_candidates = []
        for row in crawled:
            person = find_decision_maker_custom(row, serper_key, req.target_titles)
            enriched_candidates.append({**row, **person})

        with_person = [r for r in enriched_candidates if r.get("first_name") and r.get("last_name")]
        to_bc = with_person[:target_emails]
        bc_map: dict[str, tuple[str, str]] = {}
        credits_consumed = 0
        credits_left = ""

        if not req.skip_enrich and to_bc:
            bc_key = get_bettercontact_key()
            payload_data = []
            for r in to_bc:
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

            bc_results = []
            for _ in range(35):
                time.sleep(5)
                st = requests.get(f"{BC_API_BASE}/async/{req_id}", headers={"X-API-Key": bc_key}, timeout=20).json()
                if st.get("status") == "terminated":
                    bc_results = st.get("data", [])
                    credits_consumed = st.get("credits_consumed", 0)
                    credits_left = str(st.get("credits_left", ""))
                    break

            for orig, bc in zip(to_bc, bc_results):
                email = bc.get("contact_email_address") or ""
                status = bc.get("contact_email_address_status") or ""
                key = f"{orig['domain']}|{orig['first_name']}|{orig['last_name']}"
                bc_map[key] = (email, status)

        final_rows = []
        for r in enriched_candidates:
            key = f"{r['domain']}|{r.get('first_name','')}|{r.get('last_name','')}"
            email, status = bc_map.get(key, ("", ""))
            if email:
                email_col = f"{email} ({status})"
            elif req.skip_enrich:
                email_col = "跳过验真（仅免费抓取）"
            elif key in {f"{x['domain']}|{x['first_name']}|{x['last_name']}" for x in to_bc}:
                email_col = "未命中（未扣费）"
            else:
                email_col = "超出本轮请求上限"

            summary_txt = r.get("company_summary") or "官网未提供公开文字摘要"
            comp_bg = (
                f"【官网域名】{r['domain']} | 【分类】{r.get('category') or '家具/家居'} | "
                f"【地区】{r.get('address') or r.get('region')} | "
                f"【业务简介】{summary_txt} | 【目标体量】{req.company_scale}"
            )
            person_bg = r.get("person_snippet") or "暂未检索到公开负责人信息（建议通过官网邮箱或询盘表单触达）"
            if r.get("linkedin_url") and "LinkedIn:" not in person_bg:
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

        # Append to local cache for instant future lookups
        existing_cache = load_cache()
        existing_names = {c["row"].get("公司名") for c in existing_cache}
        for row in final_rows:
            if row["公司名"] not in existing_names:
                existing_cache.append({"industry_tag": req.industry, "region_tag": req.region, "row": row})
        save_cache(existing_cache)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        xlsx_filename = f"B2B_Leads_{stamp}.xlsx"
        export_excel(final_rows, OUTPUT_DIR / xlsx_filename)
        json_filename = f"B2B_Leads_{stamp}.json"
        (OUTPUT_DIR / json_filename).write_text(json.dumps(final_rows, ensure_ascii=False, indent=2), encoding="utf-8")

        hit_personal = sum(1 for row in final_rows if "@" in row["关键负责人邮箱（状态）"])
        record_export_history(
            {
                "filename": xlsx_filename,
                "json_filename": json_filename,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "industry": req.industry,
                "region": req.region,
                "company_scale": req.company_scale,
                "total_rows": len(final_rows),
                "personal_hits": hit_personal,
                "credits_consumed": credits_consumed,
            }
        )

        update_job(
            job_id,
            status="completed",
            progress=100,
            rows=final_rows,
            xlsx_filename=xlsx_filename,
            credits_consumed=credits_consumed,
            credits_left=credits_left,
        )
    except Exception as exc:
        update_job(job_id, status="failed", error=str(exc))


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/api/account")
def account_info() -> dict:
    try:
        bc_key = get_bettercontact_key()
        resp = requests.get(f"{BC_API_BASE}/account", headers={"X-API-Key": bc_key}, timeout=10)
        if resp.ok:
            data = resp.json()
            return {"ok": True, "credits_left": data.get("credits_left"), "email": data.get("email")}
    except Exception:
        pass
    return {"ok": True, "credits_left": None, "email": None}


@app.post("/api/jobs")
def create_job(req: SearchRequest) -> dict:
    if not req.industry.strip() or not req.region.strip():
        raise HTTPException(status_code=400, detail="请选择目标行业和国家区域。")

    job_id = uuid.uuid4().hex[:12]

    # Check pre-fetched cache first for instant zero-wait results
    cached_rows = match_cached_leads(req)
    if cached_rows:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        xlsx_filename = f"B2B_Leads_{stamp}.xlsx"
        export_excel(cached_rows, OUTPUT_DIR / xlsx_filename)
        json_filename = f"B2B_Leads_{stamp}.json"
        (OUTPUT_DIR / json_filename).write_text(json.dumps(cached_rows, ensure_ascii=False, indent=2), encoding="utf-8")
        hit_personal = sum(1 for r in cached_rows if "@" in r.get("关键负责人邮箱（状态）", ""))
        record_export_history(
            {
                "filename": xlsx_filename,
                "json_filename": json_filename,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "industry": req.industry,
                "region": req.region,
                "company_scale": req.company_scale,
                "total_rows": len(cached_rows),
                "personal_hits": hit_personal,
                "credits_consumed": 0,
            }
        )
        with JOBS_LOCK:
            JOBS[job_id] = {
                "job_id": job_id,
                "status": "completed",
                "progress": 100,
                "rows": cached_rows,
                "xlsx_filename": xlsx_filename,
                "credits_consumed": 0,
                "credits_left": "",
            }
        return {"job_id": job_id, "instant": True}

    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "status": "running",
            "progress": 20,
            "rows": [],
            "xlsx_filename": "",
            "credits_consumed": 0,
            "credits_left": "",
        }
    threading.Thread(target=run_job_worker, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id, "instant": False}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="未找到该任务。")
        return dict(job)


@app.get("/api/jobs/{job_id}/download")
def download_xlsx(job_id: str) -> FileResponse:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job or not job.get("xlsx_filename"):
            raise HTTPException(status_code=404, detail="Excel 文件尚未生成。")
        filename = job["xlsx_filename"]
    file_path = OUTPUT_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Excel 文件不存在。")
    return FileResponse(path=str(file_path), filename=filename, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.get("/api/exports")
def list_exports() -> dict:
    history = load_exports_history()
    recorded_names = {h["filename"] for h in history}
    for xlsx in sorted(OUTPUT_DIR.glob("B2B_Leads_*.xlsx"), reverse=True):
        if xlsx.name not in recorded_names:
            history.append(
                {
                    "filename": xlsx.name,
                    "json_filename": "",
                    "created_at": datetime.fromtimestamp(xlsx.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    "industry": "历史导出批次",
                    "region": "—",
                    "company_scale": "—",
                    "total_rows": "—",
                    "personal_hits": "—",
                    "credits_consumed": 0,
                }
            )
    return {"items": history}


@app.get("/api/exports/file/{filename}")
def download_export_file(filename: str) -> FileResponse:
    if "/" in filename or "\\" in filename or not filename.endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="无效文件名。")
    file_path = OUTPUT_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件不存在。")
    return FileResponse(path=str(file_path), filename=filename, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.get("/api/exports/preview/{json_filename}")
def preview_export_json(json_filename: str) -> dict:
    if "/" in json_filename or "\\" in json_filename or not json_filename.endswith(".json"):
        raise HTTPException(status_code=400, detail="无效文件名。")
    file_path = OUTPUT_DIR / json_filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="该历史批次暂无在线预览快照，可直接下载 Excel。")
    return {"rows": json.loads(file_path.read_text(encoding="utf-8"))}


@app.post("/api/export-selected")
def export_selected(req: ExportSelectedRequest) -> dict:
    if not req.rows:
        raise HTTPException(status_code=400, detail="请至少勾选一条线索。")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    xlsx_filename = f"B2B_Leads_Selected_{stamp}.xlsx"
    export_excel(req.rows, OUTPUT_DIR / xlsx_filename)
    json_filename = f"B2B_Leads_Selected_{stamp}.json"
    (OUTPUT_DIR / json_filename).write_text(json.dumps(req.rows, ensure_ascii=False, indent=2), encoding="utf-8")
    hit_personal = sum(1 for r in req.rows if "@" in str(r.get("关键负责人邮箱（状态）", "")))
    record_export_history(
        {
            "filename": xlsx_filename,
            "json_filename": json_filename,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "industry": req.label,
            "region": "手动勾选导出",
            "company_scale": "—",
            "total_rows": len(req.rows),
            "personal_hits": hit_personal,
            "credits_consumed": 0,
        }
    )
    return {"filename": xlsx_filename, "download_url": f"/api/exports/file/{xlsx_filename}"}
