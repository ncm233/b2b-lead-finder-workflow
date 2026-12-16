# Apollo.io Search & Export Recon Map (Clean-Room)

## 1. Scope
- **App & Platform**: Apollo.io (Web SaaS)
- **Slice**: B2B People & Company Search, Left Accordion Filter Rail, Active Filter Pills, Results Table with Email Verification Status, Detail Drawer, and Exported Lists/CSV-Excel Center.
- **Target**: B2B 外贸智能获客与背调平台 (`LeadFinder AI`).

## 2. Public Sources
| Source | URL / Reference | What it gives |
| --- | --- | --- |
| Apollo Search Filters Docs | `https://knowledge.apollo.io` (People & Company Search) | Firmographics (Location, Industry, Headcount), Job Titles & Seniority, Email Status, Exclusions |
| Apollo UI Walkthroughs | Public UI guides (`supademo.com`, `guideflow.com`) | Left collapsible accordion sidebar, right data table, top active filter bar, Email Status badges |

## 3. Screen Inventory
| ID | Screen | Route / Trigger | Purpose | Key Components | States |
| --- | --- | --- | --- | --- | --- |
| S01 | App Shell | `/` | Global navigation & credit status | Left Nav Rail (`Search`, `Exports`), Top Header, Credit Pill | default |
| S02 | Left Filter Rail | `/` (left pane) | Narrow ICP without visual clutter | Collapsible Accordion Groups (`Industry`, `Location`, `Scale`, `Job Titles`, `Email & Quota`, `More Filters`), Sticky Primary CTA | collapsed, expanded, custom-input, loading |
| S03 | Search Results Table | `/` (right pane) | Inspect & select B2B leads | Active Filter Pills Bar, Bulk Action Bar, Segmented Channel Filter, Lead Table with Email Status Pills | empty, loading-progress, filled, filtered |
| S04 | Lead Detail Drawer | Click any table row | Read full company & person background | Slide-over Drawer, Verification Badge, Links, Full Research Blocks | closed, open |
| S05 | Exports Center | Top/Left Nav -> `Exports` | Manage & re-open exported `.xlsx` files | Exports History Table, Download `.xlsx`, Online Preview | empty, filled |

## 4. User Flows
- **F01 Discover & Verify B2B Leads**: `S02 expand/pick dropdowns -> click Search -> S03 progress & logs -> S03 filled table -> S04 inspect drawer -> export .xlsx`
- **F02 Post-Filter & Selective Export**: `S03 pick channel filter / check rows -> click Export Selected -> download .xlsx`
- **F03 Revisit Export History**: `S01 switch to Exports -> S05 click Preview -> S03 loads snapshot`

## 5. Components
- `SidebarNav`, `AccordionSection`, `SelectWithCustom`, `ActiveFilterBar`, `ProgressBanner`, `LeadTable`, `EmailStatusBadge`, `DetailDrawer`, `ExportsTable`

## 6. Inferred Data Model
- `SearchJob`: `job_id, status (queued|running|completed|failed), progress, stage, logs[], rows[], xlsx_filename, credits_consumed, credits_left`
- `LeadRow`: `公司名, 在线询盘表单 URL, 企业官方社媒主页, 官网邮箱, 关键负责人邮箱（状态）, 公司官方电话, 公司背调, 负责人背调`
- `ExportRecord`: `filename, json_filename, created_at, industry, region, company_scale, total_rows, personal_hits, credits_consumed`
