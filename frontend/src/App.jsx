import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const INDUSTRY_OPTIONS = [
  { value: "实木家具, 客厅家具", label: "实木家具 & 客厅家具" },
  { value: "家居装饰, 软装", label: "家居装饰 & 软装摆件" },
  { value: "户外家具, 花园家具", label: "户外 & 花园休闲家具" },
  { value: "办公家具, 商用家具", label: "办公 & 酒店商用家具" },
  { value: "定制橱柜, 全屋家居", label: "定制橱柜 & 全屋家居" },
  { value: "家居照明, 灯具", label: "家居照明 & 装饰灯具" },
  { value: "__custom__", label: "自定义行业关键词..." },
];

const REGION_OPTIONS = [
  { value: "美国高点", label: "美国 · 高点/北卡 (High Point NC · 家具之都)" },
  { value: "美国洛杉矶", label: "美国 · 洛杉矶 (Los Angeles · 美西家居中心)" },
  { value: "美国纽约", label: "美国 · 纽约 (New York · 高端软装采购)" },
  { value: "美国达拉斯", label: "美国 · 达拉斯 (Dallas · 南部家居展贸)" },
  { value: "德国科隆", label: "德国 · 科隆 (Cologne · 欧洲家具展中心)" },
  { value: "德国慕尼黑", label: "德国 · 慕尼黑 (Munich)" },
  { value: "英国伦敦", label: "英国 · 伦敦 (London · 英国设计家居)" },
  { value: "意大利米兰", label: "意大利 · 米兰 (Milan · 欧洲家居设计之都)" },
  { value: "加拿大多伦多", label: "加拿大 · 多伦多 (Toronto)" },
  { value: "澳大利亚悉尼", label: "澳大利亚 · 悉尼 (Sydney)" },
  { value: "欧美家具主流市场", label: "欧美主流市场交叉 (高点+科隆+伦敦)" },
  { value: "__custom__", label: "自定义国家/城市..." },
];

const SCALE_OPTIONS = [
  { value: "中小批量采购 / 独立家居品牌与展厅", label: "中小批量采购（独立家居品牌 / 展厅）" },
  { value: "大型连锁零售商 / 家居买手店", label: "大型连锁零售商 / 家居买手店" },
  { value: "区域家具批发商与进口商", label: "区域家具批发商与进口商" },
  { value: "__custom__", label: "自定义体量定位..." },
];

const COUNT_OPTIONS = [3, 5, 10, 20, 50];

const TITLE_OPTIONS = [
  { value: "Buyer", label: "买手 Buyer" },
  { value: "Purchasing", label: "采购 Purchasing" },
  { value: "Procurement", label: "供应链采购 Procurement" },
  { value: "Merchandising", label: "选品总监 Merchandising" },
  { value: "Founder", label: "创始人 Founder" },
  { value: "Owner", label: "店主/老板 Owner" },
];

function Accordion({ title, badge, defaultOpen = false, children }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="acc-group">
      <button type="button" className="acc-header" onClick={() => setOpen((v) => !v)}>
        <span className="acc-title">
          {title}
          {badge ? <span className="acc-badge">{badge}</span> : null}
        </span>
        <span className="acc-chevron">{open ? "▾" : "▸"}</span>
      </button>
      {open ? <div className="acc-body">{children}</div> : null}
    </div>
  );
}

function EmailStatusCell({ raw }) {
  if (!raw) return <span className="muted">—</span>;
  const m = raw.match(/^([^\s]+@[^\s]+)\s*\(([^)]+)\)$/);
  if (!m) return <span className="pill pill-muted">{raw}</span>;
  const isOk = m[2] === "deliverable";
  return (
    <div>
      <div className="email-text">{m[1]}</div>
      <span className={`pill ${isOk ? "pill-ok" : "pill-safe"}`}>
        {isOk ? "✓ Verified" : "~ Catch-all Safe"}
      </span>
    </div>
  );
}

function LinksCell({ raw }) {
  if (!raw || raw === "—") return <span className="muted">—</span>;
  return (
    <div className="links-col">
      {raw
        .split(";")
        .map((s) => s.trim())
        .filter(Boolean)
        .map((url) => (
          <a
            key={url}
            className="link-chip"
            href={url}
            target="_blank"
            rel="noreferrer"
            onClick={(e) => e.stopPropagation()}
            title={url}
          >
            {url.replace(/^https?:\/\/(www\.)?/, "")}
          </a>
        ))}
    </div>
  );
}

function App() {
  const [view, setView] = useState("search");
  const [credits, setCredits] = useState(null);

  const [industrySel, setIndustrySel] = useState(INDUSTRY_OPTIONS[0].value);
  const [industryCustom, setIndustryCustom] = useState("");
  const [regionSel, setRegionSel] = useState(REGION_OPTIONS[0].value);
  const [regionCustom, setRegionCustom] = useState("");
  const [scaleSel, setScaleSel] = useState(SCALE_OPTIONS[0].value);
  const [scaleCustom, setScaleCustom] = useState("");
  const [targetEmails, setTargetEmails] = useState(5);
  const [titles, setTitles] = useState(TITLE_OPTIONS.map((t) => t.value));
  const [excludeKw, setExcludeKw] = useState("");
  const [skipEnrich, setSkipEnrich] = useState(false);

  const [running, setRunning] = useState(false);
  const [rows, setRows] = useState([]);
  const [downloadUrl, setDownloadUrl] = useState("");
  const [postFilter, setPostFilter] = useState("all");
  const [kwFilter, setKwFilter] = useState("");
  const [selectedIdx, setSelectedIdx] = useState(new Set());
  const [drawerRow, setDrawerRow] = useState(null);
  const [exportsList, setExportsList] = useState([]);

  const pollRef = useRef(null);

  useEffect(() => {
    fetch("/api/account")
      .then((r) => r.json())
      .then((d) => {
        if (d.credits_left !== null && d.credits_left !== undefined) setCredits(d.credits_left);
      })
      .catch(() => {});
    return () => {
      if (pollRef.current) clearTimeout(pollRef.current);
    };
  }, []);

  const activeIndustry = industrySel === "__custom__" ? industryCustom.trim() : industrySel;
  const activeRegion = regionSel === "__custom__" ? regionCustom.trim() : regionSel;
  const activeScale = scaleSel === "__custom__" ? scaleCustom.trim() : scaleSel;

  const counts = useMemo(
    () => ({
      all: rows.length,
      personal: rows.filter((r) => (r["关键负责人邮箱（状态）"] || "").includes("@")).length,
      public: rows.filter((r) => r["官网邮箱"] && r["官网邮箱"] !== "—").length,
      form: rows.filter((r) => r["在线询盘表单 URL"] && r["在线询盘表单 URL"] !== "—").length,
      phone: rows.filter((r) => r["公司官方电话"] && r["公司官方电话"] !== "—").length,
    }),
    [rows]
  );

  const filteredRows = useMemo(() => {
    const kw = kwFilter.trim().toLowerCase();
    return rows.filter((r) => {
      if (postFilter === "personal" && !(r["关键负责人邮箱（状态）"] || "").includes("@")) return false;
      if (postFilter === "public" && (!r["官网邮箱"] || r["官网邮箱"] === "—")) return false;
      if (postFilter === "form" && (!r["在线询盘表单 URL"] || r["在线询盘表单 URL"] === "—")) return false;
      if (postFilter === "phone" && (!r["公司官方电话"] || r["公司官方电话"] === "—")) return false;
      if (kw && !JSON.stringify(r).toLowerCase().includes(kw)) return false;
      return true;
    });
  }, [rows, postFilter, kwFilter]);

  function toggleTitle(val) {
    setTitles((prev) => (prev.includes(val) ? prev.filter((x) => x !== val) : [...prev, val]));
  }

  function resetFilters() {
    setIndustrySel(INDUSTRY_OPTIONS[0].value);
    setIndustryCustom("");
    setRegionSel(REGION_OPTIONS[0].value);
    setRegionCustom("");
    setScaleSel(SCALE_OPTIONS[0].value);
    setScaleCustom("");
    setTargetEmails(5);
    setTitles(TITLE_OPTIONS.map((t) => t.value));
    setExcludeKw("");
    setSkipEnrich(false);
  }

  async function startSearch() {
    if (!activeIndustry || !activeRegion) {
      alert("请先选择或输入目标行业和国家区域！");
      return;
    }
    setRunning(true);
    try {
      const res = await fetch("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          industry: activeIndustry,
          region: activeRegion,
          company_scale: activeScale || "中小批量采购 / 独立家居品牌与展厅",
          target_emails: Number(targetEmails),
          target_titles: titles,
          exclude_keywords: excludeKw,
          skip_enrich: skipEnrich,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      const { job_id } = await res.json();
      pollJob(job_id);
    } catch (err) {
      alert("检索失败: " + err.message);
      setRunning(false);
    }
  }

  async function pollJob(jobId) {
    try {
      const res = await fetch(`/api/jobs/${jobId}`);
      const job = await res.json();
      if (job.status === "completed") {
        setRunning(false);
        setRows(job.rows || []);
        setSelectedIdx(new Set());
        setDownloadUrl(`/api/jobs/${jobId}/download`);
        if (job.credits_left) setCredits(job.credits_left);
        return;
      }
      if (job.status === "failed") {
        setRunning(false);
        alert("检索失败: " + (job.error || "未知错误"));
        return;
      }
      pollRef.current = setTimeout(() => pollJob(jobId), 1500);
    } catch {
      pollRef.current = setTimeout(() => pollJob(jobId), 2500);
    }
  }

  async function loadExports() {
    const res = await fetch("/api/exports");
    const data = await res.json();
    setExportsList(data.items || []);
  }

  async function previewHistory(jsonFile, xlsxFile) {
    const res = await fetch(`/api/exports/preview/${encodeURIComponent(jsonFile)}`);
    if (!res.ok) {
      alert("该历史批次暂无在线预览，请直接下载 Excel");
      return;
    }
    const data = await res.json();
    setRows(data.rows || []);
    setSelectedIdx(new Set());
    setDownloadUrl(`/api/exports/file/${encodeURIComponent(xlsxFile)}`);
    setView("search");
  }

  async function exportSelected() {
    const picked = Array.from(selectedIdx).map((i) => filteredRows[i]).filter(Boolean);
    if (!picked.length) return;
    const res = await fetch("/api/export-selected", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rows: picked, label: activeIndustry || "精选线索" }),
    });
    const data = await res.json();
    if (data.download_url) window.open(data.download_url, "_blank");
  }

  function copyMarkdown() {
    const target = selectedIdx.size > 0 ? Array.from(selectedIdx).map((i) => filteredRows[i]) : filteredRows;
    if (!target.length) return;
    const headers = [
      "公司名",
      "在线询盘表单 URL",
      "企业官方社媒主页",
      "官网邮箱",
      "关键负责人邮箱（状态）",
      "公司官方电话",
      "公司背调",
      "负责人背调",
    ];
    const lines = [
      "| " + headers.join(" | ") + " |",
      "| " + headers.map(() => ":---").join(" | ") + " |",
      ...target.map(
        (r) => "| " + headers.map((h) => String(r[h] || "—").replace(/\|/g, "\\|").replace(/\n/g, " ")).join(" | ") + " |"
      ),
    ];
    navigator.clipboard.writeText(lines.join("\n")).then(() => alert(`已复制 ${target.length} 条 Markdown 表格！`));
  }

  return (
    <div className="app-shell">
      <aside className="nav-rail">
        <div className="nav-brand">
          <div className="brand-mark">A</div>
          <div>
            <div className="brand-name">LeadFinder</div>
            <div className="brand-sub">家具家居获客工作台</div>
          </div>
        </div>

        <nav className="nav-menu">
          <button
            type="button"
            className={`nav-btn ${view === "search" ? "active" : ""}`}
            onClick={() => setView("search")}
          >
            <span>🔍</span> 找客户 (Search)
          </button>
          <button
            type="button"
            className={`nav-btn ${view === "exports" ? "active" : ""}`}
            onClick={() => {
              setView("exports");
              loadExports();
            }}
          >
            <span>📁</span> 导出结果页 (Exports)
          </button>
        </nav>

        <div className="nav-footer">
          <div className="credit-label">账户剩余查询额度</div>
          <div className="credit-box">
            <strong>{credits !== null ? credits : "—"}</strong> Credits
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="top-bar">
          <div className="top-title">
            {view === "search" ? "People & Company Search · 欧美家具家居买家库" : "Exports Center · 历史导出结果中心"}
          </div>
          <div className="top-actions">
            <button
              type="button"
              className="btn-outline"
              onClick={() => {
                setView("exports");
                loadExports();
              }}
            >
              查看导出结果页
            </button>
          </div>
        </header>

        {view === "search" ? (
          <div className="search-split">
            <aside className="filter-sidebar">
              <div className="filter-top-head">
                <span>Search Filters</span>
                <button type="button" className="link-reset" onClick={resetFilters}>
                  重置
                </button>
              </div>

              <div className="filter-scroll">
                <Accordion title="家具 / 家居品类" badge={activeIndustry ? "1" : ""} defaultOpen={true}>
                  <select
                    className="apollo-select"
                    value={industrySel}
                    onChange={(e) => setIndustrySel(e.target.value)}
                  >
                    {INDUSTRY_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                  {industrySel === "__custom__" && (
                    <input
                      className="apollo-input mt-8"
                      placeholder="输入家居细分品类，逗号分隔"
                      value={industryCustom}
                      onChange={(e) => setIndustryCustom(e.target.value)}
                    />
                  )}
                </Accordion>

                <Accordion title="核心采购国家与城市" badge={activeRegion ? "1" : ""} defaultOpen={true}>
                  <select
                    className="apollo-select"
                    value={regionSel}
                    onChange={(e) => setRegionSel(e.target.value)}
                  >
                    {REGION_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                  {regionSel === "__custom__" && (
                    <input
                      className="apollo-input mt-8"
                      placeholder="例如：美国西雅图, 荷兰"
                      value={regionCustom}
                      onChange={(e) => setRegionCustom(e.target.value)}
                    />
                  )}
                </Accordion>

                <Accordion title="客户体量与获取数量" badge={`${targetEmails}个`} defaultOpen={true}>
                  <label className="sub-label">客户基本体量</label>
                  <select
                    className="apollo-select"
                    value={scaleSel}
                    onChange={(e) => setScaleSel(e.target.value)}
                  >
                    {SCALE_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                  {scaleSel === "__custom__" && (
                    <input
                      className="apollo-input mt-8"
                      placeholder="输入目标体量定位"
                      value={scaleCustom}
                      onChange={(e) => setScaleCustom(e.target.value)}
                    />
                  )}

                  <label className="sub-label mt-10">一次获取邮箱数量</label>
                  <select
                    className="apollo-select"
                    value={targetEmails}
                    onChange={(e) => setTargetEmails(Number(e.target.value))}
                  >
                    {COUNT_OPTIONS.map((n) => (
                      <option key={n} value={n}>
                        {n} 个
                      </option>
                    ))}
                  </select>
                </Accordion>

                <Accordion title="采购决策人职位" badge={`${titles.length}`} defaultOpen={false}>
                  <div className="chk-list">
                    {TITLE_OPTIONS.map((t) => (
                      <label key={t.value} className="chk-row">
                        <input
                          type="checkbox"
                          checked={titles.includes(t.value)}
                          onChange={() => toggleTitle(t.value)}
                        />
                        <span>{t.label}</span>
                      </label>
                    ))}
                  </div>
                </Accordion>

                <Accordion
                  title="高级筛选 & 排除词"
                  badge={excludeKw || skipEnrich ? "已启用" : ""}
                  defaultOpen={false}
                >
                  <label className="sub-label">排除关键词</label>
                  <input
                    className="apollo-input"
                    placeholder="如：secondhand, repair"
                    value={excludeKw}
                    onChange={(e) => setExcludeKw(e.target.value)}
                  />
                  <label className="chk-row mt-10">
                    <input
                      type="checkbox"
                      checked={skipEnrich}
                      onChange={(e) => setSkipEnrich(e.target.checked)}
                    />
                    <span>仅展示官网公开渠道</span>
                  </label>
                </Accordion>
              </div>

              <div className="filter-cta">
                <button type="button" className="btn-apollo" disabled={running} onClick={startSearch}>
                  {running ? "正在检索客户..." : "立即检索客户邮箱"}
                </button>
              </div>
            </aside>

            <section className="results-pane">
              <div className="active-bar">
                <span className="active-pill">品类: {activeIndustry || "未选"}</span>
                <span className="active-pill">地区: {activeRegion || "未选"}</span>
                <span className="active-pill">体量: {activeScale || "默认"}</span>
                <span className="active-pill">数量: {targetEmails}</span>
              </div>

              <div className="results-toolbar">
                <div className="seg-tabs">
                  {[
                    ["all", `全部 (${counts.all})`],
                    ["personal", `直达邮箱 (${counts.personal})`],
                    ["public", `官网邮箱 (${counts.public})`],
                    ["form", `询盘表单 (${counts.form})`],
                    ["phone", `官方电话 (${counts.phone})`],
                  ].map(([k, lbl]) => (
                    <button
                      key={k}
                      type="button"
                      className={`seg-tab ${postFilter === k ? "active" : ""}`}
                      onClick={() => setPostFilter(k)}
                    >
                      {lbl}
                    </button>
                  ))}
                  <input
                    className="kw-search"
                    placeholder="表内关键词过滤..."
                    value={kwFilter}
                    onChange={(e) => setKwFilter(e.target.value)}
                  />
                </div>

                <div className="action-btns">
                  <button type="button" className="btn-outline" onClick={copyMarkdown}>
                    复制 Markdown
                  </button>
                  {selectedIdx.size > 0 && (
                    <button type="button" className="btn-blue" onClick={exportSelected}>
                      导出勾选 ({selectedIdx.size})
                    </button>
                  )}
                  {downloadUrl && (
                    <a className="btn-green" href={downloadUrl}>
                      下载完整 Excel (.xlsx)
                    </a>
                  )}
                </div>
              </div>

              <div className="table-card">
                {rows.length === 0 ? (
                  <div className="empty-state">
                    <h3>选择左侧家具家居品类与目标购买地区，点击「立即检索客户邮箱」</h3>
                    <p>支持欧美高点、洛杉矶、科隆、伦敦、米兰等主流家居采购市场，一键呈现客户邮箱与企业背调。</p>
                  </div>
                ) : (
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th style={{ width: 36 }}>
                            <input
                              type="checkbox"
                              checked={filteredRows.length > 0 && selectedIdx.size === filteredRows.length}
                              onChange={(e) => {
                                if (e.target.checked) setSelectedIdx(new Set(filteredRows.map((_, i) => i)));
                                else setSelectedIdx(new Set());
                              }}
                            />
                          </th>
                          <th>公司名</th>
                          <th>关键负责人邮箱（状态）</th>
                          <th>官网邮箱</th>
                          <th>在线询盘表单 URL</th>
                          <th>企业官方社媒主页</th>
                          <th>公司官方电话</th>
                          <th>公司背调</th>
                          <th>负责人背调</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredRows.map((r, idx) => {
                          const name = r["公司名"] || "?";
                          return (
                            <tr key={idx} className="data-row" onClick={() => setDrawerRow(r)}>
                              <td onClick={(e) => e.stopPropagation()}>
                                <input
                                  type="checkbox"
                                  checked={selectedIdx.has(idx)}
                                  onChange={(e) => {
                                    const next = new Set(selectedIdx);
                                    if (e.target.checked) next.add(idx);
                                    else next.delete(idx);
                                    setSelectedIdx(next);
                                  }}
                                />
                              </td>
                              <td>
                                <div className="comp-cell">
                                  <div className="avatar">{name.charAt(0).toUpperCase()}</div>
                                  <strong>{name}</strong>
                                </div>
                              </td>
                              <td>
                                <EmailStatusCell raw={r["关键负责人邮箱（状态）"]} />
                              </td>
                              <td className="email-wrap">{r["官网邮箱"]}</td>
                              <td>
                                <LinksCell raw={r["在线询盘表单 URL"]} />
                              </td>
                              <td>
                                <LinksCell raw={r["企业官方社媒主页"]} />
                              </td>
                              <td className="mono nowrap">{r["公司官方电话"]}</td>
                              <td>
                                <div className="clamp-2">{r["公司背调"]}</div>
                              </td>
                              <td>
                                <div className="clamp-2">{r["负责人背调"]}</div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </section>
          </div>
        ) : (
          <div className="exports-pane">
            <div className="table-card">
              <div className="exports-head">
                <div>
                  <strong>历史导出结果中心</strong>
                  <span className="muted ml-8">每次检索自动归档的 `.xlsx` 文件，支持下载或一键载入工作台预览</span>
                </div>
                <button type="button" className="btn-outline" onClick={loadExports}>
                  刷新列表
                </button>
              </div>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>导出文件名</th>
                      <th>生成时间</th>
                      <th>目标品类</th>
                      <th>采购地区</th>
                      <th>企业数</th>
                      <th>个人邮箱命中</th>
                      <th>消耗额度</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {exportsList.length === 0 ? (
                      <tr>
                        <td colSpan={8} style={{ textAlign: "center", padding: 36 }} className="muted">
                          暂无导出记录
                        </td>
                      </tr>
                    ) : (
                      exportsList.map((it) => (
                        <tr key={it.filename}>
                          <td className="mono">{it.filename}</td>
                          <td>{it.created_at}</td>
                          <td>{it.industry}</td>
                          <td>{it.region}</td>
                          <td>{it.total_rows}</td>
                          <td>{it.personal_hits}</td>
                          <td>{it.credits_consumed}</td>
                          <td>
                            <div className="action-btns">
                              <a className="btn-green" href={`/api/exports/file/${encodeURIComponent(it.filename)}`}>
                                下载 Excel
                              </a>
                              {it.json_filename && (
                                <button
                                  type="button"
                                  className="btn-outline"
                                  onClick={() => previewHistory(it.json_filename, it.filename)}
                                >
                                  在线预览
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </div>

      {drawerRow && (
        <div className="drawer-backdrop" onClick={() => setDrawerRow(null)}>
          <div className="drawer" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <div>
                <h3>{drawerRow["公司名"]}</h3>
                <div className="muted">官方电话：{drawerRow["公司官方电话"]}</div>
              </div>
              <button type="button" className="btn-outline" onClick={() => setDrawerRow(null)}>
                关闭
              </button>
            </div>
            <div className="drawer-sec">
              <h4>关键负责人邮箱（状态）</h4>
              <EmailStatusCell raw={drawerRow["关键负责人邮箱（状态）"]} />
            </div>
            <div className="drawer-sec">
              <h4>负责人背调</h4>
              <div className="pre-wrap">{drawerRow["负责人背调"]}</div>
            </div>
            <div className="drawer-sec">
              <h4>公司背调</h4>
              <div className="pre-wrap">{drawerRow["公司背调"]}</div>
            </div>
            <div className="drawer-sec">
              <h4>其他官方渠道</h4>
              <div>
                <strong>官网邮箱：</strong>
                {drawerRow["官网邮箱"]}
              </div>
              <div className="mt-8">
                <strong>询盘表单：</strong>
                <LinksCell raw={drawerRow["在线询盘表单 URL"]} />
              </div>
              <div className="mt-8">
                <strong>社媒主页：</strong>
                <LinksCell raw={drawerRow["企业官方社媒主页"]} />
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
