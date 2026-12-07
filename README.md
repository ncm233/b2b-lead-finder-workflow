# B2B 外贸智能获客工作流（开箱即用版）

本工具包用于按 **「目标国家/城市 × 目标行业」** 自动发现欧美/全球潜在企业客户，提取官网免费邮箱、在线询盘表单 URL、官方社媒主页、公司电话、关键负责人个人工作邮箱（BetterContact 验真）及公司/负责人背调，并导出为标准 **Excel（`.xlsx`）** 文件。

*(注：本交付包专注精准获客与背调，不包含邮件群发模块。)*

---

## 1. 在新电脑上自动安装

1. 确保电脑已安装 **Python 3.10+**（安装时勾选 `Add Python to PATH`）。
2. 将整个 `b2b-lead-finder-workflow` 文件夹复制到目标电脑任意目录。
3. **双击运行 `install.bat`**（或在 PowerShell 中运行 `.\INSTALL.ps1`）：
   * 自动创建独立 `.venv` 虚拟环境；
   * 自动安装 `requests`、`beautifulsoup4`、`openpyxl`；
   * 自动将内置 `.env` 中的 API Key 注入本机用户环境变量与 `~/.bettercontactrc`，开箱即用，无需手动配置密钥。

---

## 2. 使用方式

* **方式一（搭配 AI 助手使用，推荐）**：让 AI 助手阅读本目录下的 `WORKFLOW.md`，助手会自动按 4 步流程向您提问（国家/行业/体量 → 邮箱数量 → 输出文字表格 + Excel → 反问补充需求）。
* **方式二（命令行直接运行）**：
  ```powershell
  .\.venv\Scripts\python.exe run_lead_finder.py `
    --regions "Munich Germany,Chicago USA" `
    --keywords "industrial automation equipment manufacturer,medical device manufacturer" `
    --target-emails 10
  ```
  结果将自动保存在 `output\B2B_Leads_时间戳.xlsx`。
