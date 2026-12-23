# Colab / MiniMax-H3 长视频生成调研与 FrameForge 功能一方案

> 数据核查日期：2026-12-22（全部 Star / Fork / 最近更新时间来自 GitHub API 实时抓取）

---

## 一、全部 18 个候选项目合并总表（按 Stars 降序）

| # | 项目 / 仓库 | 类别 | Stars | Forks | 最近更新 | 核心功能 | 底层实现方式 |
| :-: | :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| 1 | [JuneYaooo/rea-video](https://github.com/JuneYaooo/rea-video) | 视频逆向 / 协议 | **20,992** | 2,949 | `2026-12-22` | 逐镜逆向任意视频（区分实拍/AI/代码），输出开放标准 `VIDEO.md` 分镜复刻方案 | Python + VLM/Agent + `VIDEO.md` 中间表示 |
| 2 | [AIMixer/ComfyUI_MiniMaxH3_Director](https://github.com/AIMixer/ComfyUI_MiniMaxH3_Director) | 长视频导演台 | **3,152** | 385 | `2026-12-14` | 官方 ComfyUI MiniMax-H3 多段音视频时间轴导演台 | JS 前端时间轴 UI + ComfyUI 自定义节点 |
| 3 | [sfumato-ai/tela](https://github.com/sfumato-ai/tela) | 极速推理引擎 | **2,782** | 304 | `2026-12-21` | **比 ComfyUI 快 81%**，3GB 显存流式推理，支持原生 4–16MP 静图与 FL2VA 首尾帧 | 纯 C++20 / CUDA 裸机引擎（无需 ComfyUI） |
| 4 | [NikoDemon80/ComfyUI-H3-Motion-Context](https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context) | 片段无缝续接 | **1,539** | 172 | `2026-12-12` | H3 片段链式续接标杆，让画面运动与音频跨接点真正连续不断裂 | ComfyUI 自定义节点（潜空间/上下文接力） |
| 5 | [nkxx188/ComfyUI-MiniMaxH3-Easy](https://github.com/nkxx188/ComfyUI-MiniMaxH3-Easy) | 一体化工作流 | **957** | 67 | `2026-11-13` | 紧凑统一工作流，支持 T2V/I2V/首尾帧/参考图 + `@` 引用 + 内联对话块 | ComfyUI 自定义节点 |
| 6 | [Songssx/ComfyUI-MiniMaxH3-TimelineDirector](https://github.com/Songssx/ComfyUI-MiniMaxH3-TimelineDirector) | 时间轴导演台 | **830** | 86 | `2026-12-16` | 可编辑参考媒体时间轴导演台，面向 H3 Ref2V 多镜头编排 | ComfyUI 节点 + 前端时间轴 UI |
| 7 | [SwotAtmk/infinite-creation](https://github.com/SwotAtmk/infinite-creation) | 全自动长片 Agent | **522** | 117 | `2026-12-22` | 提交小说/剧本 → ComfyUI-MiniMaxH3 + Agent + Skill **全自动无限生产不限时长视频** | Agent + Skill + ComfyUI 自动化调度 |
| 8 | [knoic/ComfyUI-MiniMaxH3-PrefixStream](https://github.com/knoic/ComfyUI-MiniMaxH3-PrefixStream) | 流式长视频 | **469** | 60 | `2026-12-22` | MiniMax-H3 流式长视频生成套件 | ComfyUI 自定义节点 |
| 9 | [LeonQ8/ComfyUI-ALLinONE-MinimaxH3](https://github.com/LeonQ8/ComfyUI-ALLinONE-MinimaxH3) | 全能单节点 | **381** | 51 | `2026-12-21` | 单节点整合 T2V/T2I/I2V/R2V/遮罩/音频驱动/关键帧/续接与 Motion Context 链 | ComfyUI 单节点集成 |
| 10 | [gnipbao/minimax-h3-video-reverse-skill](https://github.com/gnipbao/minimax-h3-video-reverse-skill) | 视频逆向（Skill） | **368** | 52 | `2026-10-02` | H3 视频反推 Skill（AUTO/T2VA/I2V/DUAL + 中文教程与验证工具） | Agent Skill + Python |
| 11 | [benjiyaya/ComfyUI-ReaVideoBreakdown](https://github.com/benjiyaya/ComfyUI-ReaVideoBreakdown) | 视频逆向（ComfyUI） | **210** | 27 | `2026-11-24` | `rea-video` 风格 ComfyUI 拆镜节点，复用 H3 原生 VLM 输出 `VIDEO.md` + Ref2VA（最多 9 图） | ComfyUI 自定义节点 |
| 12 | [dseditor/h3-colab-skill](https://github.com/dseditor/h3-colab-skill) | Colab Agent Skill | **150** | 26 | `2026-11-19` | 在 Colab L4 GPU 上做生图/口播/延伸/TTS 的多模态 Agent Skill（配套 `dseditor/minimax-h3-colab`） | Agent Skill + 纯标准库 Python 调 ComfyUI API |
| 13 | [killkli/minimax-h3-colab-skill](https://github.com/killkli/minimax-h3-colab-skill) | Colab Agent Skill | **142** | 31 | `2026-10-17` | 面向 Codex 的独立 H3 Colab 参考图生视频 Skill，偏 A100 批次调度 | Agent Skill + Python |
| 14 | [Astral-xm/ComfyUI-MiniMax-ContextIR](https://github.com/Astral-xm/ComfyUI-MiniMax-ContextIR) | 提示词 + 全家桶 | **48** | 5 | `2026-12-16` | 8 节点全家桶（Context IR / Audio Lock / Tiled Sampler 等）。⚠️ **已停更，合并至 `Astral-xm/ComfyUI-Astral-Manage`** | ComfyUI 自定义节点 |
| 15 | [aroslanov/ComfyUI-VideoAnalyzer](https://github.com/aroslanov/ComfyUI-VideoAnalyzer) | 视频逆向（ComfyUI） | **33** | 4 | `2026-09-27` | 自包含 VLM 加载器，将视频转为 H3 提示词 | ComfyUI 自定义节点 |
| 16 | [luxu1999/ComfyUI-MiniMaxH3-ChainDirector](https://github.com/luxu1999/ComfyUI-MiniMaxH3-ChainDirector) | 长视频拼接 | **30** | 4 | `2026-08-31` | 单节点分段（R2V+I2V 首帧锁定接力）+ 自动拼接音视频 | 轻量 ComfyUI 自定义节点 |
| 17 | [byenzinoai/ComfyUI-Enzino-Video2Prompt](https://github.com/byenzinoai/ComfyUI-Enzino-Video2Prompt) | 视频逆向（ComfyUI） | **13** | 1 | `2026-11-21` | 本地 Qwen 模型读视频，毫秒级切镜输出 H3 官方格式提示词 | ComfyUI 自定义节点（本地推理） |
| 18 | [deancyl/colab-minimax-h3-studio](https://github.com/deancyl/colab-minimax-h3-studio) | Colab 长视频 | **0** | 0 | `2026-12-20` | 四维防漂移连贯长片工作室（Free T4 多账号接力 + Drive 断点续传，新发布） | Windows 客户端 + Colab Notebooks + Skill |

---

## 二、FrameForge 第一个落地功能：几分钟短剧级长视频全自动生成

### 推荐 5 阶段流水线（专为 Colab L4 + 本地 Agent 生图设计）

```text
[阶段 1: 本地编剧]     创意/故事大纲 → 分镜脚本 (storyboard.json / VIDEO.md)
                          ↓ (含角色设定、每镜 5~8s 时长、运镜、台词、转场类型)
[阶段 2: 本地美术]     本地生图 (Nano Banana) → 角色定妆照/场景图 (一致性锚点)
                          → 逐镜生成关键帧首图 (必要时加尾图) + H3 Ref2VA 提示词
                          ↓ (以上全在本地完成，0 CU 消耗)
[阶段 3: 云端开机]     agy-colab-panel 查初始 CU + 抢 L4 → 官方 Colab MCP 自动部署引擎
                          ↓
[阶段 4: 逐镜生成]     按分镜转场类型自动切换：
                          · 同场景连续镜头 → Motion Context / 上镜尾帧无缝接力
                          · 跨场景/切镜头  → 角色定妆照 + 本镜关键帧 Ref2VA 锁脸锁画风
                          → 每镜算完立刻下载回本地，支持断点续传 & 单镜重抽
                          ↓
[阶段 5: 剪辑对账]     本地 FFmpeg 按转场拼接 + 响度统一 + 铺全局 BGM + 字幕
                          → agy-colab-panel 一键释放 L4 + 自动输出本次 CU 账单
```

### 每个阶段精准参考的核心仓库（只看这 5 个就够）

| 阶段 | 首选参考仓库 | 借鉴什么 |
| :--- | :--- | :--- |
| **1. 分镜协议 & 自动拆剧** | [JuneYaooo/rea-video](https://github.com/JuneYaooo/rea-video) + [SwotAtmk/infinite-creation](https://github.com/SwotAtmk/infinite-creation) | 借鉴 `rea-video` 的 `VIDEO.md` 分镜标准（天然兼容后续 Remotion / 3D 扩展），借鉴 `infinite-creation` 从小说/剧本全自动拆镜与资产管理的 Agent 编排逻辑 |
| **2. L4 量化模型与 API 模板** | [dseditor/minimax-h3-colab](https://github.com/dseditor/minimax-h3-colab)（含 `h3-colab-skill`） | 直接复用已验证的 L4 24GB 量化四件套（`PRISM_int8` 6 步出片 + `qwen3vl_32b_nvfp4` + `video_vae_int8_convrot` + `audio_vae_fp32`）与 `cu130` 环境检查 |
| **3. 连续镜头无缝接力** | [NikoDemon80/ComfyUI-H3-Motion-Context](https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context) | 解决同场景跨片段动作/音频断裂的核心节点（后续可按需参考 `LeonQ8/ComfyUI-ALLinONE-MinimaxH3` 简化节点图） |
| **4. 极速推理备选（省 CU）** | [sfumato-ai/tela](https://github.com/sfumato-ai/tela) | 等 ComfyUI 管线跑通后，重点评估切换为 `tela`（C++20/CUDA，比 ComfyUI 快 81%，自带 FL2VA 首尾帧），把 2 分钟短剧的 L4 耗时与 CU 成本压到一半 |

### 成本与耗时预估（Colab L4）
- **2 分钟短剧** ≈ 18～24 个分镜（每镜 5～7 秒）
- L4 跑 ComfyUI `PRISM_int8`（6 步）平均约 2.5～3.5 分钟/镜 → 总计约 **1～1.3 小时** → 约消耗 **1.5～2.2 CU**（当前余额 `198.99 CU`，够做近百条）。
