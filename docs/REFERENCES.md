# 上游参考仓库与基线 Commit 记录（References & Baseline Commits）

> 基线采集日期：**2026-12-23**
> 用途：记录 FrameForge 架构设计、云端配方、节点依赖与二期规划所参考的上游开源仓库及其当时的 **HEAD Commit SHA**，方便后续做**增量对比**（直接点击表中 `对比增量` 链接即可查看自基线以来的所有新提交）。

---

## 一、核心基础设施与已集成依赖

| 仓库 | 分支 | 基线 Commit | 提交日期 | Stars | 参考/集成内容 | 增量追踪 |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| [googlecolab/google-colab-cli](https://github.com/googlecolab/google-colab-cli) | `main` | [`8ba63ff1702d`](https://github.com/googlecolab/google-colab-cli/commit/8ba63ff1702dc15a7ac47bf68d187ca826f1d9b7) | 2026-12-15 | 4,952 | Google 官方 Colab CLI（`colab new/exec/upload/download/usage/stop`，跨 Agent 免 GCP OAuth 驱动 A） | [对比增量](https://github.com/googlecolab/google-colab-cli/compare/8ba63ff1702dc15a7ac47bf68d187ca826f1d9b7...main) |
| [cyscjl/agy-colab-panel](https://github.com/cyscjl/agy-colab-panel) | `main` | [`08b9399ec237`](https://github.com/cyscjl/agy-colab-panel/commit/08b9399ec237e75495d67bbe9a4352d97505a0a5) | 2026-12-15 | 74 | Colab 算力面板插件与 `agy-colab-panel-sniper` MCP（CU 余额、速率、保活、释放核验；实测 `v1.4.1`，驱动 B） | [对比增量](https://github.com/cyscjl/agy-colab-panel/compare/08b9399ec237e75495d67bbe9a4352d97505a0a5...main) |
| [Comfy-Org/ComfyUI](https://github.com/Comfy-Org/ComfyUI) | `master` | [`908b255d8482`](https://github.com/Comfy-Org/ComfyUI/commit/908b255d84823bcd8449ce149bdd1ef3706a6490) | 2026-12-22 | 152,569 | 云端 L4 推理底座，原生内置 `MiniMaxH3ReferenceToVideo` / `LoadAudio` 等节点 | [对比增量](https://github.com/Comfy-Org/ComfyUI/compare/908b255d84823bcd8449ce149bdd1ef3706a6490...master) |
| [NikoDemon80/ComfyUI-H3-Motion-Context](https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context) | `main` | [`a3dcceab0329`](https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context/commit/a3dcceab0329ca7afcd6d2eb9ea3dcfeeeea3d76) | 2026-12-12 | 1,541 | MiniMax-H3 `motion_extend` 连续镜头续接自定义节点 | [对比增量](https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context/compare/a3dcceab0329ca7afcd6d2eb9ea3dcfeeeea3d76...main) |
| [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | `master` | [`619594221564`](https://github.com/SYSTRAN/faster-whisper/commit/619594221564e7928c830db85773aa407a047dcc) | 2026-12-21 | 27,723 | 可选本地离线毫秒级字幕语音对齐引擎（`pipeline/subtitle_aligner.py`） | [对比增量](https://github.com/SYSTRAN/faster-whisper/compare/619594221564e7928c830db85773aa407a047dcc...master) |

---

## 二、Colab 视频生成与 MiniMax-H3 生态参考

| 仓库 | 分支 | 基线 Commit | 提交日期 | Stars | 参考价值 | 增量追踪 |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| [dseditor/minimax-h3-colab](https://github.com/dseditor/minimax-h3-colab) | `main` | [`44708d4aa17e`](https://github.com/dseditor/minimax-h3-colab/commit/44708d4aa17e30fc8b56be375387ba2106936a9c) | 2026-11-05 | 100 | L4 24GB 跑 MiniMax-H3 的 CUDA 13 + int8/NVFP4 量化四件套配方 | [对比增量](https://github.com/dseditor/minimax-h3-colab/compare/44708d4aa17e30fc8b56be375387ba2106936a9c...main) |
| [dseditor/h3-colab-skill](https://github.com/dseditor/h3-colab-skill) | `main` | [`8d4bbb18c3a0`](https://github.com/dseditor/h3-colab-skill/commit/8d4bbb18c3a0bc53d0bfcd8a730aa829699f22c2) | 2026-11-19 | 151 | Agent Skill 调度 Colab GPU 生成多模态资产的设计参考 | [对比增量](https://github.com/dseditor/h3-colab-skill/compare/8d4bbb18c3a0bc53d0bfcd8a730aa829699f22c2...main) |
| [deancyl/colab-minimax-h3-studio](https://github.com/deancyl/colab-minimax-h3-studio) | `main` | [`3d906debd185`](https://github.com/deancyl/colab-minimax-h3-studio/commit/3d906debd1856b31c86f8f23f5c0ee81b258fc08) | 2026-12-22 | 0 | 长视频防漂移连拍与断点续传思路参考 | [对比增量](https://github.com/deancyl/colab-minimax-h3-studio/compare/3d906debd1856b31c86f8f23f5c0ee81b258fc08...main) |
| [AIMixer/ComfyUI_MiniMaxH3_Director](https://github.com/AIMixer/ComfyUI_MiniMaxH3_Director) | `main` | [`6aad6daaa8b8`](https://github.com/AIMixer/ComfyUI_MiniMaxH3_Director/commit/6aad6daaa8b80f4231ba624a5a85bcaf4df9fe26) | 2026-12-14 | 3,158 | 多段音视频导演台与跨镜头衔接思路参考 | [对比增量](https://github.com/AIMixer/ComfyUI_MiniMaxH3_Director/compare/6aad6daaa8b80f4231ba624a5a85bcaf4df9fe26...main) |
| [Isi-dev/Google-Colab_Notebooks](https://github.com/Isi-dev/Google-Colab_Notebooks) | `main` | [`80bbe5655a49`](https://github.com/Isi-dev/Google-Colab_Notebooks/commit/80bbe5655a494f2d9d9366617338a1cd3a6aea54) | 2026-12-20 | 607 | 最活跃的 ComfyUI Colab 模型配方合集（Wan 2.2 / LTX-2 / Hunyuan 等） | [对比增量](https://github.com/Isi-dev/Google-Colab_Notebooks/compare/80bbe5655a494f2d9d9366617338a1cd3a6aea54...main) |
| [Square-Zero-Labs/Wan2GP-on-Colab](https://github.com/Square-Zero-Labs/Wan2GP-on-Colab) | `main` | [`283d0014cbdf`](https://github.com/Square-Zero-Labs/Wan2GP-on-Colab/commit/283d0014cbdfd9790668312847d3bc0badaafcd6) | 2026-11-12 | 226 | 低显存优化多模型 Colab 方案参考（支持 MiniMax / Wan / LTX） | [对比增量](https://github.com/Square-Zero-Labs/Wan2GP-on-Colab/compare/283d0014cbdfd9790668312847d3bc0badaafcd6...main) |

---

## 三、二期规划参考（视频逆向 / H5 代码渲染 / AI 定制配乐）

| 仓库 | 分支 | 基线 Commit | 提交日期 | Stars | 拟接入阶段与用途 | 增量追踪 |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| [JuneYaooo/rea-video](https://github.com/JuneYaooo/rea-video) | `main` | [`80deb2b46c09`](https://github.com/JuneYaooo/rea-video/commit/80deb2b46c09242aa3bf20fcd2ba65beb84c0345) | 2026-12-22 | 21,140 | `VIDEO.md` 分层蓝图灵感来源；Phase 2.1 已接入 `import-rea` 与 `video_drive` 高保真复刻 | [对比增量](https://github.com/JuneYaooo/rea-video/compare/80deb2b46c09242aa3bf20fcd2ba65beb84c0345...main) |
| [JuneYaooo/capsule-cinema](https://github.com/JuneYaooo/capsule-cinema) | `main` | — | 2026-12 | — | 配方模板系统（`recipes/`）、代表性难点镜先验门禁（Representative-Scene Gate）与 Release QA 流程设计参考 | [查看仓库](https://github.com/JuneYaooo/capsule-cinema) |
| [gnipbao/minimax-h3-video-reverse-skill](https://github.com/gnipbao/minimax-h3-video-reverse-skill) | `codex/initial-release` | [`2fd1cc182606`](https://github.com/gnipbao/minimax-h3-video-reverse-skill/commit/2fd1cc182606b81b69e0a9dca31c6cc7c2e973af) | 2026-10-02 | 369 | 二期参考：H3 视频反推提示词 Skill（AUTO / T2VA / I2V / DUAL） | [对比增量](https://github.com/gnipbao/minimax-h3-video-reverse-skill/compare/2fd1cc182606b81b69e0a9dca31c6cc7c2e973af...codex/initial-release) |
| [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) | `main` | [`2d96e28ff3a3`](https://github.com/heygen-com/hyperframes/commit/2d96e28ff3a39d8369ae182e387bc4883cb0f5d5) | 2026-12-23 | 112,272 | 二期 H5/代码视频引擎首选（HTML/CSS/GSAP/Three.js 确定性渲染 MP4） | [对比增量](https://github.com/heygen-com/hyperframes/compare/2d96e28ff3a39d8369ae182e387bc4883cb0f5d5...main) |
| [remotion-dev/remotion](https://github.com/remotion-dev/remotion) | `main` | [`3cb38ad519f5`](https://github.com/remotion-dev/remotion/commit/3cb38ad519f52c183ba31c63b7d7767aa7484ff6) | 2026-12-22 | 81,002 | 二期 React/TSX 程序化动效、科普标注覆盖层与数据可视化引擎 | [对比增量](https://github.com/remotion-dev/remotion/compare/3cb38ad519f52c183ba31c63b7d7767aa7484ff6...main) |
| [ace-step/ACE-Step-1.5](https://github.com/ace-step/ACE-Step-1.5) | `main` | [`2e59c9d00d62`](https://github.com/ace-step/ACE-Step-1.5/commit/2e59c9d00d62c86ddb3d3b779203a20663f001f7) | 2026-12-14 | 16,459 | 二期云端 AI 分段定制无版权 BGM 引擎（`bgm_segments.provider = colab_acestep`） | [对比增量](https://github.com/ace-step/ACE-Step-1.5/compare/2e59c9d00d62c86ddb3d3b779203a20663f001f7...main) |
