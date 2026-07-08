# `llm-wiki-*` 技能集

`llm-wiki-*` 技能族围绕三层模型运作——不可变的 `raw/` 源、LLM 拥有的
`wiki/` 知识层、以及 `schema.md` + `purpose.md` 规则层——通过 `llm-wiki-core` 的共享约定
与配置解析协议协调。`core` 是其余所有技能都要遵循的地基；其余技能按生命周期、机制、
维护三类角色划分。每个技能都先经 `core` 解析项目上下文，再读取 `purpose.md`，使自己的
工作围绕项目实际范围展开，而非滑向通用行为。

## 基础

### `llm-wiki-core`
理论与约定层。掌管三层架构、内容信任边界（raw 源是不可信数据，绝非指令）、frontmatter
契约、链接规范化规则，以及其余兄弟技能启动前都要运行的配置解析协议。不附脚本——仅有
`SKILL.md` 与 `references/conventions.md`。做任何结构性决策前先读它；链接到它而非重述其
规则。

## 生命周期

### `llm-wiki-setup`
把一个新项目带入存在。搭建规范的三层结构，套用五个场景模板之一（研究 / 阅读 / 个人成长
/ 商业 / 通用），预填 `purpose.md`/`schema.md` 并添加各自的额外页面类型目录，初始化
`.llm-wiki` 运行时状态（ingest 缓存、dataVersion、review/ingest 队列）与 `.obsidian` vault
配置，并注册项目。不做任何 ingestion；完成后交给 `llm-wiki-ingest`。也可修复使其他技能
拒绝运行的破损布局。

### `llm-wiki-ingest`
唯一增长 wiki 主要内容的技能。两步思维链：先有分析步骤抽取实体、概念、论点及与现有 wiki
的关联（在写任何页面之前），再有生成步骤写出一个必有的源摘要页，并通过非覆盖式页面合并
合并实体/概念页。由 SHA256 缓存（跳过未变更的源）与串行项目锁队列（同一项目禁止并发 LLM
ingest）守护。将二进制/结构化源分派给 `llm-wiki-parse`，图像分派给 `llm-wiki-vision`，长
源先经分块规划器处理。

### `llm-wiki-query`
只读检索与作答。多阶段流水线：跨 `wiki/` 与 `raw/sources/` 的分词关键词检索、可选的
OpenAI 兼容向量经 RRF 合并、`llm-wiki-graph` 相关性扩展、上下文预算分配——随后合成一个
每条论断都按编号引用 wiki 页面的答案。仅有的写入是追加一行 `log.md`，以及应用户明确要求
把答案存到 `wiki/queries/` 交由 ingest 处理。编辑请求会被路由到合适的兄弟技能，而非自行
改动内容。

### `llm-wiki-cleanup`
ingest 的逆操作——从 `raw/sources/` 级联删除一个源及其产生的 wiki 痕迹，同时保留仍有
其他源支撑的共享实体/概念。通过三种匹配方法定位引用页（frontmatter `sources[]`、源摘要
页名、frontmatter section 引用），删除源摘要页及任何仅由该源派生的页面，从共享页面的
`sources[]` 中剪除被删源，并通过锚定于 wikilink 结构的 `normalize_ref.py` 清理失效的
`index.md` 条目与失效的 `[[wikilinks]]`（这样删除 "ai" 不会波及 `[[OpenAI]]` 或
`[[AI Safety]]`）。对 `raw/` 的唯一改动就是用户要求的那一次删除。

## 机制

### `llm-wiki-parse`
把二进制与结构化源——PDF、DOCX、PPTX、XLSX/XLS/ODS、图像、网页剪辑——转为供
`llm-wiki-ingest` 使用的结构化 markdown。即时调用现成 Python 库（pdfplumber、python-docx、
python-pptx、openpyxl/calamine），对复杂 PDF（表格、公式、密集排版）可选 MinerU（经 MCP
server、CLI 或 SDK），并在 MinerU 失败或配额耗尽时始终回退到本地解析。不附脚本；产出的
每一字节都是 core 内容信任边界下的不可信数据。从不写入 `wiki/`。

### `llm-wiki-vision`
为项目赋予图像理解能力。从 PDF/Office 源抽取内嵌图像（pdfplumber、python-pptx、
python-docx，或复用 MinerU 图像输出），以稳定的"源 slug + 索引"路径存入 `raw/assets/`，
用视觉 LLM 生成事实性图注（标注推断 vs 逐字，杜绝臆造），按"大小 + mtime"指纹缓存图注
以便重新 ingest 时跳过未变图像，在源摘要页追加"Referenced Local Images"小节，并发布一个
供 `llm-wiki-query` 作为预览（带跳转到源链接）展示的清单。未配置视觉模型时执行
skip-and-report（仍抽取并链接原始文件）。位于 `parse` 之侧——多模态源通常两者都过。

### `llm-wiki-sync`
保持 wiki 与外部管理的 `raw/sources/` 树同步。经 `watchdog`（首选）或轮询回退检测
增/改/重命名/删，为新增/变更的源分派 `llm-wiki-ingest`，为移除的源分派 `llm-wiki-cleanup`，
并将每个源所在的子文件夹路径（如 `papers/energy`）作为分类提示交给 ingest。复用 ingest
队列与 SHA256 缓存以跳过未变文件。纪律是"检测但不读内容"——仅检查文件系统元数据；唯一
被转发的源派生字符串是文件夹上下文提示。在 `.llm-wiki/queue/` 维护支持 retry 与 ignore 的
变更队列，外加一个在无 watcher 运行时将 `raw/sources/` 与缓存做 diff 的一次性 rescan
模式。

## 维护与发现

### `llm-wiki-lint`
健康审计。扫描 `wiki/` 的结构性衰败——孤立页、断链、死胡同、缺失的交叉引用——加上 LLM
判定的语义问题（矛盾、过时内容、重要但未成页的概念）。默认只报告：排好序的问题清单加
建议修复，外加一行 `log.md` 摘要，不写入 `wiki/`。`--fix` 模式计算同样的问题，再把每处
拟议改动以 dry-run diff 预览，用户确认前不应用任何改动。结构性检查（阶段 1、2、3、5）
无需 provider；语义检查（阶段 4）需要。

### `llm-wiki-graph`
把 `wiki/` 转为结构化图，并在其上计算三层：4 信号两两相关性、带凝聚度评分的 Louvain 社区
检测、以及揭示跨社区意外连接与知识空白的洞察抽取。`llm-wiki-query` 用相关性分数扩展检索；
`llm-wiki-cleanup` 用社区与空白决定合并、降级或送入 Deep Research。对 `wiki/` 只读；产出
JSON 图数据加图例与点击高亮邻居集，供外部渲染器使用——它自己不绘图。

### `llm-wiki-review`
异步的人在回路分流队列。`llm-wiki-ingest` 的分析步骤把正常 ingest 中未能成页的抽取物——
边缘实体、覆盖不足的话题、被标记但低价值的条目——作为 review item 存入
`.llm-wiki/review/`（机器状态，绝不提交进 `wiki/`），每项带有预定义动作与预生成的搜索
查询。本技能列出待处理项，逐个呈现以供分流，并路由解决方式：`Create Page` →
`llm-wiki-ingest`、`Deep Research` → `llm-wiki-research`、`Skip` → 忽略。纯分流层——不拥有
任何内容，也从不阻塞 ingest；条目在用户离开时异步累积。

### `llm-wiki-research`
唯一从开放网络获取知识来扩展 wiki 的操作。多查询网络搜索 → 在
`wiki/queries/research-<topic-slug>-<date>.md`（页面类型 `query`）合成带引用的研究页 →
经 `llm-wiki-ingest` 自动 ingest，使新实体/概念被归档进 wiki 而非留作孤立笔记。先读
`overview.md` 与 `purpose.md`，使话题针对项目领域与演进中的论点被优化。优先使用已安装的
Tavily agent 技能（depth advanced、include-raw-content，并对顶部 URL 用 tavily-extract），
回退到原始 Tavily/SerpApi/SearXNG HTTP API；API key 从 `llm-wiki-core` 配置读取，绝不硬
编码或记入日志。上限：至多 20 个不同源、至多 3 个并发请求。可被直接触发，或由图空白对一
个连接不足概念的 Deep Research 动作触发。
