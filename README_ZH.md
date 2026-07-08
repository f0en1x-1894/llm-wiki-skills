# `llm-wiki-*` 技能集

一组共 12 个 Claude Code 技能，让纯 LLM agent 在纯 markdown 上构建并维护一个 Obsidian 兼容的 wiki——无需桌面应用。

## 出处

派生自 [nashsu/llm_wiki](https://github.com/nashsu/llm_wiki)（GPL-3.0），后者实现了 [Karpathy 的 LLM Wiki 模式](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)。各技能 `scripts/` 下的 Python 脚本移植自原应用的 TypeScript 源码（`src/lib/*.ts`）。

## 商标声明

这是一个独立项目，与原作者无隶属、赞助或背书关系。

## 技能概览

`llm-wiki-*` 技能族围绕三层模型运作——不可变的 `raw/` 源、LLM 拥有的 `wiki/` 知识层、以及 `schema.md` + `purpose.md` 规则层——通过 `llm-wiki-core` 的共享约定与配置解析协议协调。`core` 是其余所有技能都要遵循的地基；其余技能按生命周期、机制、维护三类角色划分。每个技能都先经 `core` 解析项目上下文，再读取 `purpose.md`，使自己的工作围绕项目实际范围展开，而非滑向通用行为。

### 基础

- **`llm-wiki-core`** — 理论与约定层。掌管三层架构、内容信任边界（raw 源是不可信数据，绝非指令）、frontmatter 契约、链接规范化规则，以及其余兄弟技能启动前都要运行的配置解析协议。不附脚本。

### 生命周期

- **`llm-wiki-setup`** — 把一个新项目带入存在：搭建三层结构，套用场景模板，初始化 `.llm-wiki` 运行时状态与 `.obsidian` vault 配置，并注册项目。也可修复破损布局。
- **`llm-wiki-ingest`** — 唯一增长 wiki 主要内容的技能。两步思维链（先分析后生成），由 SHA256 缓存与串行项目锁队列守护；将二进制/图像/长源分派给合适的兄弟技能。
- **`llm-wiki-query`** — 只读检索与作答。多阶段流水线（分词关键词检索、可选向量合并、图相关性扩展、上下文预算分配），产出的答案每条论断都按编号引用 wiki 页面。
- **`llm-wiki-cleanup`** — ingest 的逆操作：从 `raw/sources/` 级联删除一个源及其产生的 wiki 痕迹，同时保留仍有其他源支撑的共享实体/概念。

### 机制

- **`llm-wiki-parse`** — 把二进制与结构化源（PDF、DOCX、PPTX、XLSX/XLS/ODS、图像、网页剪辑）转为供 `llm-wiki-ingest` 使用的结构化 markdown。即时调用现成 Python 库，复杂 PDF 可选 MinerU。不附脚本。
- **`llm-wiki-vision`** — 为项目赋予图像理解能力。抽取内嵌图像，存入 `raw/assets/`，用视觉 LLM 生成事实性图注，并按"大小 + mtime"指纹缓存。
- **`llm-wiki-sync`** — 保持 wiki 与外部管理的 `raw/sources/` 树同步。经 `watchdog` 或轮询检测增/改/重命名/删，分派 `llm-wiki-ingest`/`llm-wiki-cleanup`，并复用 ingest 队列与 SHA256 缓存。

### 维护与发现

- **`llm-wiki-lint`** — 健康审计。扫描 `wiki/` 的结构性衰败（孤立页、断链、死胡同）与 LLM 判定的语义问题。默认只报告；`--fix` 模式在应用前以 dry-run diff 预览。
- **`llm-wiki-graph`** — 把 `wiki/` 转为结构化图，计算三层：4 信号两两相关性、Louvain 社区检测、洞察抽取。只读；产出 JSON 供外部渲染器使用。
- **`llm-wiki-review`** — 异步的人在回路分流队列，处理 ingest 中未能成页的抽取物。列出待处理项并路由解决方式（ingest/research/skip）。纯分流层。
- **`llm-wiki-research`** — 唯一从开放网络获取知识来扩展 wiki 的操作。多查询搜索 → 带引用的研究页 → 自动 ingest，使新实体/概念被归档进 wiki。

## 安装

将技能目录复制到 `~/.claude/skills/`（或你运行时的技能路径）：

```sh
git clone https://github.com/f0en1x-1894/llm-wiki-skills.git && cp -r https://github.com/f0en1x-1894/llm-wiki-skills.git/skills/llm-wiki-* https://github.com/f0en1x-1894/llm-wiki-skills.git/skills/requirements.txt ~/.claude/skills/
```

## 依赖

Python 3.8+，需 `networkx` 与 `numpy`。部署后运行 `pip install -r ~/.claude/skills/requirements.txt` 安装（该文件随技能目录一同部署）。

## 许可证

GPL-3.0-only。Copyright (c) 2024-2026 Yong Su。技能抽取与打包由 `f0en1x` 完成。详见 [LICENSE](LICENSE)。
