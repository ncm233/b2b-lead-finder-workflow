"""FastAPI Web Application for B2B Lead Finder Workflow (Apollo-style SaaS Edition)."""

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
    serper_post,
    parse_linkedin_title,
)

app = FastAPI(title="Apollo-Style B2B 外贸智能获客平台")
app.add_middleware(GZipMiddleware, minimum_size=500)
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
EXPORTS_META_PATH = OUTPUT_DIR / "exports_history.json"

CN_REGION_MAP = {
    "德国慕尼黑": "Munich Germany",
    "慕尼黑": "Munich Germany",
    "德国斯图加特": "Stuttgart Germany",
    "斯图加特": "Stuttgart Germany",
    "德国柏林": "Berlin Germany",
    "德国法兰克福": "Frankfurt Germany",
    "德国汉堡": "Hamburg Germany",
    "德国": "Munich Germany, Stuttgart Germany",
    "美国芝加哥": "Chicago USA",
    "芝加哥": "Chicago USA",
    "美国底特律": "Detroit USA",
    "底特律": "Detroit USA",
    "美国俄亥俄": "Ohio USA",
    "美国加州": "California USA",
    "美国德州": "Texas USA",
    "美国波士顿": "Boston USA",
    "美国": "Chicago USA, Detroit USA",
    "英国伦敦": "London UK",
    "英国曼彻斯特": "Manchester UK",
    "英国": "London UK, Birmingham UK",
    "法国巴黎": "Paris France",
    "法国": "Paris France, Lyon France",
    "意大利米兰": "Milan Italy",
    "意大利": "Milan Italy",
    "荷兰": "Eindhoven Netherlands",
    "加拿大": "Toronto Canada",
    "澳大利亚": "Sydney Australia",
    "欧美": "Munich Germany, Chicago USA",
}

CN_INDUSTRY_MAP = {
    "精密五金": "industrial automation equipment manufacturer, precision machinery manufacturer",
    "五金": "machinery equipment manufacturer, hardware equipment manufacturer",
    "机械": "precision machinery manufacturer",
    "自动化": "industrial automation equipment manufacturer",
    "工业自动化": "industrial automation equipment manufacturer",
    "机器人": "industrial robotics manufacturer",
    "医疗器械": "medical device manufacturer",
    "医疗": "medical device manufacturer",
    "汽配": "automotive parts equipment manufacturer",
    "汽车零部件": "automotive components manufacturer",
    "汽车": "automotive equipment manufacturer",
    "电子": "electronics equipment manufacturer",
    "新能源": "renewable energy equipment manufacturer",
    "储能": "energy storage system manufacturer",
    "照明": "commercial lighting manufacturer",
    "灯具": "lighting fixture manufacturer",
    "家具": "commercial furniture manufacturer",
    "包装": "packaging machinery manufacturer",
    "模具": "plastic molding equipment manufacturer",
    "航空": "aerospace components manufacturer",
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
    return list(dict.fromkeys(result)) or ["Munich Germany"]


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
                result.append(f"{p} manufacturer")

    scale_low = company_scale.lower()
    if any(k in scale_low for k in ("批发", "经销商", "代理", "distributor", "wholesaler")):
        result = [re.sub(r"manufacturer$", "distributor", kw) for kw in result]
    return list(dict.fromkeys(result)) or ["industrial automation equipment manufacturer"]


def find_decision_maker_custom(row: dict, serper_key: str, target_titles: list[str]) -> dict:
    """Resolve decision maker using custom target job titles."""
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

    titles = target_titles or ["Purchasing", "Procurement", "Supply Chain", "Engineering", "Founder", "CEO"]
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
    company_scale: str = "中小批量 OEM / 50件起订"
    target_emails: int = 5
    target_titles: list[str] = ["Procurement", "Purchasing", "Supply Chain", "Engineering", "Founder", "CEO"]
    exclude_keywords: str = ""
    skip_enrich: bool = False


class ExportSelectedRequest(BaseModel):
    rows: list[dict]
    label: str = "精选导出"


def update_job(job_id: str, **kwargs) -> None:
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)


def append_log(job_id: str, msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id]["logs"].append(f"[{ts}] {msg}")


def run_job_worker(job_id: str, req: SearchRequest) -> None:
    try:
        serper_key = get_serper_key()
        regions = translate_regions(req.region)
        keywords = translate_industries(req.industry, req.company_scale)
        target_emails = max(1, min(req.target_emails, 100))
        max_companies = max(target_emails * 2, 12)
        excludes = [x.strip().lower() for x in re.split(r"[,，、;]+", req.exclude_keywords) if x.strip()]

        update_job(
            job_id,
            status="running",
            progress=10,
            stage="正在检索目标国家与行业企业官网...",
        )
        append_log(job_id, f"检索区域: {', '.join(regions)}")
        append_log(job_id, f"行业关键词: {', '.join(keywords)} | 目标职位: {', '.join(req.target_titles)}")

        companies = discover_companies(regions, keywords, max_companies, serper_key)
        if excludes:
            before = len(companies)
            companies = [
                c for c in companies
                if not any(ex in (c.get("company_name", "") + " " + c.get("category", "")).lower() for ex in excludes)
            ]
            append_log(job_id, f"排除词过滤 ({', '.join(excludes)}): {before} -> {len(companies)} 家企业。")
        else:
            append_log(job_id, f"Stage 1A 完成：去重后发现 {len(companies)} 家独立企业官网。")

        if not companies:
            update_job(job_id, status="completed", progress=100, stage="未检索到匹配企业，请放宽条件", rows=[])
            return

        update_job(job_id, progress=35, stage=f"正在并发抓取 {len(companies)} 家官网（询盘表单/社媒/公开邮箱）...")
        with ThreadPoolExecutor(max_workers=10) as pool:
            crawled = list(pool.map(crawl_website, companies))

        update_job(job_id, progress=55, stage="正在按指定职位挖掘关键负责人及背调...")
        enriched_candidates = []
        for row in crawled:
            person = find_decision_maker_custom(row, serper_key, req.target_titles)
            enriched_candidates.append({**row, **person})

        with_person = [r for r in enriched_candidates if r.get("first_name") and r.get("last_name")]
        append_log(job_id, f"关键人识别完成：命中 {len(with_person)}/{len(enriched_candidates)} 家核心负责人。")

        to_bc = with_person[:target_emails]
        bc_map: dict[str, tuple[str, str]] = {}
        credits_consumed = 0
        credits_left = ""

        if not req.skip_enrich and to_bc:
            update_job(
                job_id,
                progress=72,
                stage=f"正在通过 BetterContact 瀑布流验真 {len(to_bc)} 位负责人的个人工作邮箱...",
            )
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
            append_log(job_id, f"BetterContact 验真批次已提交 ({req_id})，等待结果中...")

            bc_results = []
            for poll_idx in range(35):
                time.sleep(5)
                update_job(job_id, progress=min(92, 72 + poll_idx))
                st = requests.get(f"{BC_API_BASE}/async/{req_id}", headers={"X-API-Key": bc_key}, timeout=20).json()
                if st.get("status") == "terminated":
                    bc_results = st.get("data", [])
                    credits_consumed = st.get("credits_consumed", 0)
                    credits_left = str(st.get("credits_left", ""))
                    append_log(job_id, f"验真完成：消耗 {credits_consumed} 额度，剩余 {credits_left} 额度。")
                    break

            for orig, bc in zip(to_bc, bc_results):
                email = bc.get("contact_email_address") or ""
                status = bc.get("contact_email_address_status") or ""
                key = f"{orig['domain']}|{orig['first_name']}|{orig['last_name']}"
                bc_map[key] = (email, status)
        elif req.skip_enrich:
            append_log(job_id, "已开启免费模式：跳过 BetterContact 个人邮箱验真（0 额度消耗）。")

        update_job(job_id, progress=95, stage="正在整理背调结果并生成 Excel 导出文件...")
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
                email_col = "超出本轮请求数量上限，未提交查验"

            summary_txt = r.get("company_summary") or "官网未提供公开文字摘要"
            comp_bg = (
                f"【官网域名】{r['domain']} | 【分类】{r.get('category') or '制造业/设备商'} | "
                f"【地区】{r.get('address') or r.get('region')} | "
                f"【业务简介】{summary_txt} | 【目标体量参考】匹配“{req.company_scale}”定位"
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

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        xlsx_filename = f"B2B_Leads_{stamp}.xlsx"
        xlsx_path = OUTPUT_DIR / xlsx_filename
        export_excel(final_rows, xlsx_path)

        # Save JSON snapshot for previewing from the Exports page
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
        append_log(job_id, f"已生成 Excel 文件: {xlsx_filename}，并同步归档至导出中心。")

        update_job(
            job_id,
            status="completed",
            progress=100,
            stage=f"调研完成！共整理 {len(final_rows)} 家对口企业，命中 {hit_personal} 个关键人直达邮箱。",
            rows=final_rows,
            xlsx_filename=xlsx_filename,
            credits_consumed=credits_consumed,
            credits_left=credits_left,
        )
    except Exception as exc:
        append_log(job_id, f"执行出错: {exc}")
        update_job(job_id, status="failed", stage=f"任务失败: {exc}", error=str(exc))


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
        raise HTTPException(status_code=400, detail="请填写目标行业和国家区域。")
    job_id = uuid.uuid4().hex[:12]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "progress": 2,
            "stage": "任务已创建，准备启动调研引擎...",
            "logs": [],
            "rows": [],
            "xlsx_filename": "",
            "credits_consumed": 0,
            "credits_left": "",
        }
    threading.Thread(target=run_job_worker, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}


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
    """List all exported Excel files and metadata for the Export Center page."""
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
