# FrameForge

**FrameForge** 是一个面向 AI Agent 的全自动多引擎视频制片与编排仓库。通过 **5-Gate 导演协作流**，将前期策划、角色定妆、分镜关键帧、云端 Colab L4 批跑渲染（MiniMax-H3 + 跨场景多角色声纹锁）与本地零漂移后期/自动字幕整合成一套端到端自动化流水线。

---

## 核心特性（v2.0 演进已落地）

- **统一蓝图（SSOT）与全量中英双语提示词**：以 `storyboard.json` 为唯一事实源，所有英文模型提示词与导演细项均支持 `*_zh` 中英双语对照与一键中文修订提交；自动校验并编译人类可读的 `VIDEO.md`。
- **5-Tab 现代化 FrameForge Studio Web 工作台（`项目 / 作品 / 资产 / 模板 / 配置`）**：
  - **多集项目（Series）与双模式升格**：支持独立作品一键升格为多集项目（可选 **🎬 第 1 集** 或 **🎞️ 先导样片 Pilot**，提取共享角色定妆/多角度设定卡/锁定声纹/场景/道具/冻结画风，正片续拍自动继承并支持资产版本同步检测）；
  - **独立作品库与多角度定妆画廊**：独立作品库自动隐藏已归属项目的分集；单集与多集均默认支持主锁脸图 + 多角度三视图/精装设定卡、全员身高比例合照与换装变体；
  - **仅局部刷进度的无干扰审片**：自动刷新仅更新渲染进度/产物/工单状态，绝不覆盖编辑中的提示词草稿，并支持 20 版快照一键回退与多轨时间轴无 FFmpeg 连续串播。
- **🎬 分镜组（Shot Groups）与 3D 白模一镜到底**：支持将 20–60s 一镜到底拆分为多个子分镜并归入同一分镜组，共享 1 条完整 3D 母白模（Three.js / Blender，本地 0 CU），一键按子分镜时长切片回填 `drive_video` 并自动锁定组内 `prev_tail` 首尾帧衔接与无硬切转场。
- **🤝 多 Agent 协作与零 token 双向门铃（Doorbell）**：
  - 独立精简的子 Agent MCP 服务 **`frameforge-worker`**（`studio/mcp/worker_server.py`，仅暴露 6 个专职白模工具，与导演侧 `frameforge-studio` 解耦）；
  - 服务器统一维护持久化门铃日志（`_doorbell_log.json`）与按通道托管的断点游标（`_doorbell_cursors.json`），支持零 token 后台哨兵 `doorbell_watch.py` 与异步 HTTP Webhook 推送；
  - 前端审片操作（提交修订 / 审定通过 / 结束审查 / 先关机慢改）与子 Agent 交稿/打回全面接入统一门铃，实现跨进程零漏消息双向实时唤醒。
- **全能音视频引擎**：
  - **Google 官方 Colab 代理直连批跑**：MiniMax-H3 原生音画同出 + 跨场景多角色声纹锁（`Audio 1~3`）+ 首尾帧锁（`fl2va` / `prev_tail` / `next_start`）+ 视频动作锁（`video_drive`）+ MV 音频驱动对口型与重拍吸附切镜（`audio_guide`）；
  - **本地 0 CU 代码动画与多供应方 TTS**：内置 HyperFrames / Three.js 3D 白模 / Blender 2D/3D / 矢量标注叠层，以及可配置系统 TTS（Edge TTS / Google Gemini TTS / Google Cloud TTS / OpenAI 兼容 / 离线兜底）；
  - **本地零漂移后期与 Whisper 自动打轴**：实测 `0.000s` 音画漂移、双语/单语/无字幕三档 ASS 硬字幕 + 无字幕纯净母版、支持本地 NAS/热缓存/Google Drive 归档。

---

## 制片台实拍预览（四页签统一工作台）

全流程共用单一 `output/studio.html`，支持 **定妆/关键帧审图 → 10 秒自动刷新实时进度与 Phase 0 声纹试听 → 成片播放与 CU 归零对账**：

| 定妆与关键帧审图（Tab 2） | 实时进度与声纹试听（Tab 3） |
| :---: | :---: |
| ![定妆与关键帧](docs/images/studio_tab2_storyboard.png) | ![实时进度面板](docs/images/studio_tab3_progress.png) |

| 成片预览与完整 CU 账单（Tab 4） |
| :---: |
| ![成片与账单](docs/images/studio_tab4_final.png) |

---

## 快速导航

- **安装与使用指南（必读，含双 MCP 完整配置）**：[docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md)
- **系统架构与技术实现**：[docs/architecture.md](docs/architecture.md)
- **开发计划与 Phase 2 演进路线**：[docs/development-plan.md](docs/development-plan.md)
- **参考仓库与基线 Commit 记录（供增量追踪）**：[docs/REFERENCES.md](docs/REFERENCES.md)
- **Agent 与开发者规范**：[AGENTS.md](AGENTS.md)
- **导演工作流 Skill（标准自包含可发布）**：[skills/frameforge-director/SKILL.md](skills/frameforge-director/SKILL.md)

### 一键安装 Skill（支持任意 Agent）
```bash
npx skills add shineai-dev/frameforge
```
*(也可以直接 `git clone` 本仓库，并在 Antigravity 中以 `frameforge/` 作为工作区打开——`.agents/skills.json` 会自动加载 `skills/frameforge-director/`。)*

---

## 环境依赖概览（支持双云端驱动自动探测）

> 完整对比与安装指导请见 **[docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md)**。启动 Skill 时会自动检测当前可用后端：只有一个可用则自动选用，两个都可用则让你选择，都不可用则列出限制并由 Agent 指导安装。

1. **云端算力驱动（二选一，均已内置抢卡与保活）**：
   - **方案 A：`google-colab-cli`（推荐，跨 Agent 通用、免 GCP OAuth）**：[googlecolab/google-colab-cli](https://github.com/googlecolab/google-colab-cli) + 内置 `colab_cli_driver.py`（排队抢卡、4 分钟心跳保活、`colab usage` 核验归零）。原生支持 **macOS / Linux**，Windows 需在 **WSL 2** 下运行。
   - **方案 B：双 MCP（推荐 Windows 原生 + Antigravity）**：[cyscjl/agy-colab-panel](https://github.com/cyscjl/agy-colab-panel)（`agy-colab-panel-sniper`）+ Google 官方 Colab MCP（`https://colaboratory.googleapis.com/mcp`）。Windows / macOS / Linux 全平台原生免 WSL，带侧边栏可视化面板。
2. **本地依赖**：Python 3.11+、FFmpeg / ffprobe；可选安装 `faster-whisper` 用于本地离线自动字幕打轴。

---

## 目录结构

```text
frameforge/
├── .agents/skills.json                   # 声明式指向 skills/，Antigravity 打开本仓库即自动发现
├── skills/
│   └── frameforge-director/              # 标准自包含可发布 Skill（唯一源码，零构建，支持 npx skills add）
│       ├── SKILL.md                      # 5-Gate 导演工作流与 Gate 0 双后端自检
│       ├── scripts/                      # 蓝图编译、官方代理批跑、colab-cli 驱动、视频重制切片、零漂移后期、Whisper 打轴
│       ├── references/                   # JSON Schema、ComfyUI 工作流、recipes/ 实战配方库、安装指南
│       └── assets/bgm/                   # 本地 BGM 曲库索引
├── studio/                               # [可选] 跨 Agent 本地 Web 制片工作台 + 双 MCP + 存储适配层
│   ├── backend/                          # 纯 Python 标准库单实例守护进程 (HTTP + SSE + 持久化门铃中心 + local/NAS/Drive 存储)
│   ├── mcp/                              # 导演 MCP (server.py) + 独立子 Agent 白模 MCP (worker_server.py) + 零 token 门铃哨兵 (doorbell_watch.py)
│   └── web/                              # React + Vite + Tailwind 暗黑风 5-Tab 工作台 (项目/作品/资产/模板/配置 + 全局 Agent 通道)
├── docs/                                 # 完整安装指南、技术架构、路线图、上游基线 Commit 与制片台截图
├── tests/                                # 本地 0 CU 端到端、回归与 Skill 独立运行测试
├── AGENTS.md                             # 仓库工程与安全开发规范
└── works/                                # 本地作品目录（已在 .gitignore 中忽略）
```

---

## 本地测试验证

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```
