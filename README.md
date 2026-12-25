# FrameForge

**FrameForge** 是一个面向 AI Agent 的全自动多引擎视频制片与编排仓库。通过 **5-Gate 导演协作流**，将前期策划、角色定妆、分镜关键帧、云端 Colab L4 批跑渲染（MiniMax-H3 + 跨场景多角色声纹锁）与本地零漂移后期/自动字幕整合成一套端到端自动化流水线。

---

## 核心特性（v1.0 已落地）

- **统一蓝图（SSOT）**：以 `storyboard.json` 为唯一事实源，自动校验并编译人类可读的 `VIDEO.md` 与四页签统一审片台 `output/studio.html`。
- **5-Gate 零浪费制片流**：需求拍板（0 CU）→ 角色定妆定音（0 CU）→ 分镜首帧（0 CU）→ 云端 L4 批跑 → 强制释放算力与账单汇报，彻底避免盲目烧卡。
- **Google 官方 Colab 代理直连批跑**：通过 `agy-colab-panel-sniper` MCP + Google 官方 `colab` MCP 自动完成抢卡、3 步无头部署 ComfyUI/MiniMax-H3、直传素材、断点续传、单镜重抽与自动删机核验 `0 CU/h`，不依赖不稳定的第三方隧道。
- **Phase 0 棚录声纹锚点 + 跨场景声音锁**：自动为每个角色先生成干声锚点并提前拉回审片台试听，随后在所有分镜注入 `Audio 1~3` 保持跨镜头声线一致。
- **本地零漂移后期与可选 Whisper 毫秒字幕**：
  - 精确音画帧对齐 + 25ms 原位微淡入淡出消除切点爆音（实测 `0.000s` 音画漂移）；
  - 支持 `bilingual`（电影级双语 ASS 硬字幕）/ `single`（单语）/ `none`（无字幕）三档可选，同时保留无字幕纯净母版 `final_clean.mp4`；
  - 可选开启本地离线 `faster-whisper` 毫秒级口型自动打轴（纯 CPU 几秒完成）。
- **组件全面可插拔**：图片（Agent 生图 / 本地参考图）、配音与声纹（原生音画同出 + Phase 0 棚录 / 自备 `.wav` / 预留本地 TTS）、分段 BGM（本地曲库 / 自备音频 / 无 BGM / 预留 AI 生成）与字幕模式均可按需自由搭配。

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
├── studio/                               # [可选] 跨 Agent 本地 Web 制片工作台 + Stdio MCP + 存储适配层
│   ├── backend/                          # 纯 Python 标准库单实例守护进程 (HTTP + SSE + Byte-Range + local/NAS/Drive 存储)
│   ├── mcp/                              # 纯 Python 标准库跨 Agent Stdio MCP Server (自动拉起后端并返回深链接)
│   └── web/                              # React + Vite + Tailwind 暗黑风工作台 (项目库/配方库/实时审片/存储设置)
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
