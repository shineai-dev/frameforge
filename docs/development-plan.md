# FrameForge 开发计划与演进路线（Development Plan & Roadmap）

> 更新日期：2026-12-23 · 当前状态：**Phase 1（v1.0）全部完成并实战验收，准备进入 Phase 2 扩展阶段**

---

## 一、Phase 1（v1.0）完成总览 ✅

| 里程碑 | 状态 | 核心交付与实测结果 |
| :--- | :---: | :--- |
| **M1｜协议、编译与本地后期骨架** | ✅ 已完成 | 落地 `storyboard.schema.json`、`video_md.py`、ComfyUI 双工作流（`h3_ref2va.json` / `h3_motion_extend.json`）、`bgm_matcher.py`、`postprocess.py`、`preview.py` 与本地 0 CU 端到端测试。 |
| **M2｜Colab L4 全自动云端冒烟** | ✅ 已完成 | 零浏览器打通 `agy-colab-panel-sniper` + Google 官方 `colab` MCP：建机 → 3 步引导 → 渲染 5s 片段 → 拉回 → 释放 L4 核验 `0 CU/h`（实耗 `0.27 CU`）。 |
| **M3｜微短剧端到端实战（v1 & v2）** | ✅ 已完成 | 跑通《奶蛙与牛来》两代验证（v1 47s `1.13 CU` → v2 合并高潮镜 + 官方代理直连 42.4s `1.10 CU`），验证 9:16 审片台与断点续传。 |
| **M4｜跨场景声纹锁、四页签审片台与 5-Gate 导演 Skill** | ✅ 已完成 | 落地 Phase 0 棚录声纹锚点 + `Audio 1~3` 跨场景注入、四页签统一 `studio.html`、标准化 `cu_report.json` 与 `frameforge-director` 导演技能；完整验收旗舰片 `boss-sonic-laugh`（16:9 42.833s 英文原声 + 中英双语字幕，实耗 `1.0053 CU`）。 |
| **v1.0 精修｜零漂移拼接 & 可选 Whisper 自动打轴** | ✅ 已完成 | 修复硬切音频 `acrossfade` 累计漂移（实测 `0.000s` 误差）、新增 `bilingual / single / none` 三档可选 ASS 硬字幕与无字母版保留、接入可选本地离线 `faster-whisper` 毫秒级自动打轴、回归测试全绿。 |
| **v1.1｜自包含可发布 Skill & 双云端驱动（`colab-cli` + 双 MCP）** | ✅ 已完成 | 唯一源码直落 `skills/frameforge-director/`（零构建支持 `npx skills add` + `.agents/skills.json` 本地自动发现）；新增 `colab_cli_driver.py`（排队抢卡 + 4 分钟心跳保活 + `colab usage` CU 核验）与 Gate 0 双驱动自动探测/交互选型；补充 GitHub Actions CI（测试 + Gitleaks）。 |

---

## 二、Phase 2 待完成功能与技术路线（Roadmap）

一期架构已在 `storyboard.schema.json` 中预留全部多引擎插槽，二期所有能力均可**零重构增量接入**：

### 2.1 视频解析与重制管线（Video Reverse & Remake）
- **目标**：输入任意参考 MP4 视频，自动完成镜头切分、音轨剥离、逐镜画面与运镜分析，直接反向生成标准 `storyboard.json` + `VIDEO.md`，支持一键换主角、换画风重制并保留原片卡点节奏与原音轨（`audio.mode = source_audio`）。
- **参考仓库**：`JuneYaooo/rea-video`、`gnipbao/minimax-h3-video-reverse-skill`（基线 Commit 见 [REFERENCES.md](REFERENCES.md)）。
- **待办任务**：
  - [ ] 实现 `pipeline/video_reverse.py`：PySceneDetect / FFmpeg 精确切镜 + 抽帧 + 音轨分离；
  - [ ] 接入 VLM 逐镜提示词反推，自动区分实拍 / AI / 代码动画镜头；
  - [ ] 在 `studio.html` 增加「原片 vs 重制片」逐镜并排对比模式。

### 2.2 H5 / 代码视频与科普标注引擎（HyperFrames + Remotion）
- **目标**：解决 AI 视频模型不擅长精确文字、公式、UI 界面、数据图表与精准圈选标注的痛点，覆盖技术科普、产品演示与混剪视频。
- **待办任务**：
  - [ ] 实现 `engines/hyperframes/`：基于 `heygen-com/hyperframes`（HTML/CSS/GSAP/Three.js）将分镜或局部片段渲染为确定性 MP4；
  - [ ] 实现 `engines/remotion/`：基于 `remotion-dev/remotion` 渲染结构化 `overlays`（圈选、箭头、聚光灯、公式卡片、缩放高亮）并透明叠加到现有视频片段（`local_clip`）上；
  - [ ] 打通 `shots[].edit_prompt` 驱动的多子 Agent 并行单镜精剪工作流（执行前征求用户同意）。

### 2.3 本地零 GPU 配音与云端 AI 定制分段 BGM
- **目标**：补全“纯科普/解说零 GPU 成本”以及“短剧无版权定制配乐”两大音频拼图。
- **待办任务**：
  - [ ] 实现 `audio.mode = local_tts` 与 `cast[].voice_provider = local_tts`（支持 Edge-TTS / CosyVoice / Kokoro 本地预生成配音并按时长自动反推分镜秒数）；
  - [ ] 实现 `bgm_segments[].provider = colab_acestep`：在 Colab L4 上调用 `ace-step/ACE-Step-1.5` 按每段 `mood` + `description` 自动生成无版权定制 BGM。

### 2.4 原生 3D 建模视频引擎与多模型云端扩展
- **目标**：扩展更多渲染后端，降低单镜算力成本并提升复杂空间运镜可控性。
- **待办任务**：
  - [ ] 实现 `engines/blender_3d/`：由 Agent 生成 Blender Python 场景脚本并无头渲染 3D 运镜片段；
  - [ ] 云端引擎抽象扩展：除 MiniMax-H3 外，支持按分镜选择 Wan 2.2 / LTX-2 等模型配方，以及一键切换 L4 / A100 规格。

### 2.5 跨客户端兼容与开源生态完善
- **待办任务**：
  - [ ] 提供独立的轻量 CLI 封装与非 Antigravity 客户端（Claude Code / Cursor / Codex）的算力监控替代脚本，降低对单一插件客户端的耦合；
  - [ ] 提供 1~2 个不含大体积视频的最小示例 `storyboard.json` 模板（`examples/`）。
