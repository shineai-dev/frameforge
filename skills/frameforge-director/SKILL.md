---
name: frameforge-director
description: End-to-end director workflow for FrameForge multi-engine video creation (short dramas, explainers, and video remakes). Use whenever creating, planning, rendering, rerolling, or post-processing a video work inside the frameforge repository.
---

# FrameForge Director Skill

Follow this strict **5-Gate Production Workflow** (preceded by **Gate 0 Preflight**) for every video work under `works/<work_id>/`.
Single source of truth is **`storyboard.json`** (Studio Web UI renders it directly; Markdown is exported on demand via Studio's `导出 Markdown` button or optional `video_md.py render` CLI for handoff, and `output/studio.html` is an optional offline view).

> **Path Note**: All helper scripts live inside this skill's own `scripts/` directory, and schema/workflow/setup templates live inside `references/`. In the commands below, `<SKILL_DIR>` is the directory containing this `SKILL.md` (e.g. `skills/frameforge-director` when running inside the FrameForge repo, or your agent's installed skill directory when installed via `npx skills add`).

---

## Gate 0: Environment, Cloud Backend Auto-Detection & Optional Feature Preflight (0 CU)

Before starting Gate 1 on any new session, ALWAYS probe BOTH cloud backends in parallel so the user gets the smoothest available path:

1. **Probe Both Cloud Backends**:
   - **Backend A — `google-colab-cli` (Cross-Agent CLI, zero GCP OAuth)**:
     Run `python <SKILL_DIR>/scripts/colab_cli_driver.py probe` to check if `colab` CLI is installed AND authenticated (`colab usage` succeeds).
   - **Backend B — Dual-MCP (`colab` MCP + `agy-colab-panel-sniper` MCP)**:
     Check `colab` MCP (`get_subscription` or `list_runtimes`) AND `agy-colab-panel-sniper` MCP (`colab_panel_overview`).
2. **Route Strictly by Detection Result (4 Cases)**:
   - **Case 1 (Only `colab-cli` is ready)**: Automatically select **`colab-cli`** backend (using `<SKILL_DIR>/scripts/colab_cli_driver.py` for GPU sniping, 4-minute keep-alive, and `colab usage` CU verification).
   - **Case 2 (Only Dual-MCP is ready)**: Automatically select **Dual-MCP** backend (`colab` MCP + `agy-colab-panel-sniper` + `official_proxy_runner.py`).
   - **Case 3 (BOTH are ready)**: Use `ask_question` to let the user choose between **`google-colab-cli` (Recommended)** and **Dual-MCP (Antigravity 算力面板 + 官方 Colab MCP)**.
   - **Case 4 (NEITHER is ready)**: STOP and present BOTH options clearly with their trade-offs and limitations, ask the user which option they want via `ask_question`, and then **actively guide them step-by-step through installing and authenticating their chosen option** (using `references/SETUP_GUIDE.md`):
     - **Option A: `google-colab-cli`（推荐，免 GCP OAuth、支持任意 Agent）** — 零 GCP 控制台配置，`colab auth` 一步登录，内置 `colab_cli_driver.py` 补齐抢卡排队与 4 分钟保活；**限制**：官方目前仅原生支持 **macOS / Linux**，Windows 需在 **WSL 2** 下运行，且无侧边栏图形面板。
     - **Option B: 双 MCP（`agy-colab-panel` + Google 官方 Colab MCP）** — **Windows / macOS / Linux 全平台原生运行**（无需 WSL 2），带 Antigravity 侧边栏可视化算力面板；**限制**：`agy-colab-panel` 仅提供 Antigravity 插件（其他 Agent 需自行适配），且官方 Colab MCP 需在 GCP 控制台自建 Web OAuth Client。
3. **Check Optional Local Speech Alignment (`faster-whisper`)**:
   - During Gate 1, explicitly ask the user whether to enable **local `faster-whisper` millisecond subtitle alignment** (`audio.subtitle_align = "whisper"` vs `"script"`).
   - Explain clearly that it is **optional**: enabling it for the first time requires installing `faster-whisper` (`pip install faster-whisper`) and downloading one offline INT8 model into `<SKILL_DIR>/assets/models/whisper/` (`base` ~145 MB or `small` ~480 MB, recommended), after which it runs 100% offline on CPU in a few seconds. If the user prefers not to install/download it, set `audio.subtitle_align = "script"` and proceed smoothly.

---

## Director-Grade Storyboard Standard & Starter Recipes (`references/recipes/`)

Never write vague one-line prompts for zero-to-one originals. Match `rea-video`-level directorial precision on EVERY project by selecting a matching recipe from `<SKILL_DIR>/references/recipes/` (`comedy-short-drama`, `video-drive-remake`) and populating:
- Top-level **`style_anchor`** (frozen, artist-name-free, observable visual style paragraph + optional `style/anchor.jpg` confirmation image — paste verbatim at the start of every **asset** prompt, and omit redundant style prose from video prompts so reference images carry the style cleanly);
- Top-level **`rhythm`** (pacing & shot-length curve) and **`moments`** (visual hooks, twists, impact frames, punchlines);
- Top-level **`scenes[]`** (unmanned empty-set locations deduplicated by `location_time_of_day`, zero people/props) and **`props[]`** (plot-critical movable items only — exclude generic furniture/cups/doors);
- **3-Ending 4-Line Pitch (Original Dramas)**: Before writing a full original script, pitch **3 divergent 4-line endings** (1. concrete opening image, 2. audience misdirection, 3. reversal action, 4. final freeze-frame) for the user to pick from, then reverse-engineer visual setups.
- **Bilingual Prompts (`prompt_zh` + `prompt`)**: Whenever authoring or revising `shots[].prompt` (and keyframe/scene/prop/cast prompts), **ALWAYS populate the matching `*_zh` Chinese translation** so the user can read and revise directly in Chinese in Studio Web UI without editing English H3 syntax.
- **Speech-Rate & Cross-Cut Dialogue Rules**: Keep spoken Chinese dialogue `<= 5.5 chars/sec` (verified offline by `video_md.py validate`); isolate silent reactions/nods out of `dialogue`; if a line spans a shot cut (J/L-cut), write the full line in Shot 1 and write *"continues off-screen without restarting; on-screen characters remain silent"* in Shot 2 without repeating the quoted text; explicitly state that reference images lock **identity & appearance only, NOT camera angle or static pose**.
- **End-Frame Settling Rule (prevent abrupt cuts)**: keep spoken dialogue under **75%–80%** of each shot's duration, and explicitly describe a `0.8–1.0s` settled closing beat in `action_beats.end` (mouth closed, gesture landed, camera settled). For cross-scene transitions, optionally supply `keyframe_end` (supported natively by open-weights MiniMax-H3 via `h3_mode: "fl2va"` or `MiniMaxH3AddGuide(frame_idx=-1)` stacked onto `ref2va`) and/or set `transition_out` (`cut` / `crossfade` / `fade_black` / `flash_white` / `l_cut`) and `trim_end_sec`.
- **Same-Scene Continuity (`prev_tail` First) Rule**: Whenever consecutive shots (`shot_N` → `shot_N+1`) take place in the **same `scene_ref` with continuous real-time action/motion** (e.g., sprinting down the same street, continuous duel, uninterrupted dialogue in the same room — no location change or time jump), **DEFAULT to `keyframe_start_mode: "prev_tail"`** (`image_provider: "none"`, `lock_first_frame: true`, `h3_mode: "ref2va"` or `"motion_extend"`, and `transition_out: "continue"` on `shot_N`) so `shot_N+1` pixel-locks directly onto the exact tail frame of `shot_N` with zero jump-cut wardrobe/lighting drift and zero redundant Gate 2B image generation! Only use `keyframe_start_mode: "ai_generate"` when switching to a **new scene (`scene_ref` changes)**, a **time jump**, or an **intentional hard angle/insert cut**.
- **MV / Singing / Beat-Sync Track (On-Demand)**: Only when the user is making an MV or singing/beat-synced video, read `references/mv-workflow.md` for lightweight audio beat/phrase analysis (`analyze-audio`) and `audio_guide` lip-sync setup.
- **Code Animation & Precision Overlays Track (On-Demand, 0 CU)**: Only when any shot uses `hyperframes`, `remotion`, `blender_3d` (2D Grease Pencil / 3D procedural / white-model previs), `image_kenburns`, or `overlays[]`, read `references/code-animation-workflow.md` and run `scripts/code_engines.py`.
- Mark the single hardest/climax shot with **`representative: true`** and set **`render_options.representative_gate: true`** (default ON) for mandatory **Gate 3.3** single-shot preview before full batch.

---

## Reference Video Remake Track (When User Supplies a Reference MP4)

When the user wants to remake or remix an existing video, ask them to choose between two modes:
1. **快速二创档（Fast Remix, ~20s）**: Watch/analyze the reference video directly with native multimodal understanding, strip screen-recording UI/outro junk frames, and write a director-grade `storyboard.json` directly.
2. **高精度复刻档（High-Fidelity Remake via `rea-video` + `video_drive`）**:
   - Run `rea-video decompose <source.mp4> -o <work>/rea_out --no-vlm` → `rea-video review` → parallel vision subagents (with user consent) → `rea-video apply-review` (install `rea-video` from `git+https://github.com/JuneYaooo/rea-video.git`).
   - Run the deterministic importer to slice 4–9s silent H3 driving clips, wire `stems/music.wav` (`audio.mode = "source_audio"`), and generate the structural `storyboard.json` skeleton:
     ```powershell
     python <SKILL_DIR>/scripts/video_remake.py import-rea --rea-dir works/<id>/rea_out --work works/<id> --work-id <id> --title "<Title>" --source <ref.mp4> [--trim-start 0] [--trim-end <clean_end>]
     ```
   - Read `rea_out/VIDEO.md` + the imported `storyboard.json`, then semantically author the new `cast[]`, character/weapon/style swap `video_drive` prompts, `moments`, and `continuity`.
   - Proceed through **Gate 2A (new cast portraits) → Gate 3 (`h3_mode: "video_drive"`, optional Representative-Scene Gate on the `representative: true` shot first!) → Gate 3.5 (2-min hot review, extendable up to 5 min) → Gate 4 (`setpts` exact beat sync + `source_audio` BGM mix + side-by-side `output/compare.mp4` + Release QA)**.

---

### Optional Studio Web UI + MCP Integration (`frameforge-studio` MCP)
- If the cross-agent `frameforge-studio` MCP server (`studio/mcp/server.py`) is connected in the user's Agent (Antigravity, Claude Code, Cursor, Codex, etc.), prefer calling its tools (`studio_list_recipes`, `studio_create_work`, `studio_get_work`, `studio_update_storyboard`, `studio_report_progress`, `studio_get_pending_feedback`, `studio_reset_item`, `studio_start_review`, `studio_check_review`, `studio_complete_revision_round`, `studio_end_review`, `studio_storage_info`):
  - **Server-side SSOT**: Submit `storyboard` to Studio via `studio_create_work` / `studio_update_storyboard`, and **always call `studio_get_work` before Gate 2 / Gate 3 execution** to pull any edits, provider switches, or `rea_dir` paths the user modified directly in the Web UI!
  - **Always-On Review Doorbell Protocol (ALL Gates: Cold Gate 1 / 2A / 2B + Warm GPU Gate 3.2 / 3.3 / 3.5)**:
    1. **Cold Review (Gate 1 / Gate 2A / Gate 2B, 0 CU, no GPU running)**: Call `studio_start_review(work_id, gate="gate_1_design" | "gate_2a_cast" | "gate_2b_keyframes", duration_sec=0)` and paste the clickable URL. Launch the returned `doorbell_watch_cmd` in the background (`WaitMsBeforeAsync: 500`, `IsDaemon: false`; on Windows sandbox pass `BypassSandbox: true` so `127.0.0.1` loopback succeeds) and **stop calling tools** (no 120s timer needed). When the user clicks **"🚀 提交修订并唤醒 Agent"** or **"✅ 无意见，确认通过进入下一步"** in Studio, `doorbell_watch.py` wakes you immediately (<1s)!
    2. **Warm GPU Hot Review (Gate 3.2 / Gate 3.3 / Gate 3.5, GPU running)**: Call `studio_start_review(work_id, gate, duration_sec=120)` and paste the clickable URL. Immediately launch `doorbell_watch_cmd` in the background (`WaitMsBeforeAsync: 500`, `IsDaemon: false`; `BypassSandbox: true` on Windows sandbox) **AND** call `schedule(DurationSeconds: 120, TimerCondition: "any", ...)` as the 2-minute GPU safety fallback, then stop calling tools.
       - **Tip for Gate 3.3 Representative Trial**: Run the single `representative: true` shot with `quality_preset: "fast_preview"` (~3 min) first to lock action pacing & framing before switching to `balanced_cinema` (~8.5 min/shot) or `action_hq` for full batch!
    3. When woken up (by doorbell OR timer OR user reply), call `studio_check_review(work_id)` and follow its `decision`:
       - `wait_more`: user added new revision items or extended `+1~5 min` (or cold review still waiting) — re-launch `doorbell_watch_cmd` (plus timer if hot review) and wait.
       - `shutdown_and_pause`: user clicked **"先关机，稍后慢慢改"** — **immediately release the Colab GPU (verify `0 CU/h`)**, notify the user GPU is safely shut down, and wait until the user finishes editing and tells you "继续".
       - `execute_revisions`: apply **every** pending item in `pending_items[]` (revise prompts / regenerate assets), then call `studio_complete_revision_round(work_id)` and re-enter `studio_start_review` for the next check.
       - `proceed_next`: no pending revisions remain and user approved (or hot timer expired) — call `studio_end_review(work_id)` and immediately advance to the next gate (or release GPU into Gate 4).
  - **Deluxe Character Sheet (`sheet_mode: "deluxe_sheet"`)**: For lead characters when `sheet_mode == "deluxe_sheet"`, read `references/character-sheet-spec.md` and generate a rich 3:4 vertical multi-panel character sheet (Hero portrait + 6-angle poses + macro details + 4 expressions + color swatches + 3 lighting tests), referencing `data/templates/media/deluxe_character_sheet_example.jpg` for layout structure if available.
  - **Cloud L4 1080p Upscale & RIFE 48/60fps**: Whenever the user requests `1080p` (`resolution.width >= 1920` or `height >= 1920`) or `48/60fps` (`resolution.fps >= 48`), ALWAYS set `render_options.cloud_upscale` (`"1080p_photo"` for photoreal/3D or `"1080p_anime"` for 2D anime) and `render_options.cloud_fps` (`48` or `60`) so Colab L4 GPU runs Real-ESRGAN + RIFE instead of local CPU FFmpeg.
  - Calling any `studio_*` tool automatically ensures the singleton local Core Backend Daemon (which hosts the built React Web UI) is running and returns a **clickable deep-link URL** (e.g. `http://127.0.0.1:8765/#/works/<work_id>?tab=design`).
  - **Gate ↔ Studio UI Unified Naming** (always use the Studio UI's Chinese Tab & `[01]`–`[06]` section names when talking to the user instead of internal `Phase 0` / `Step 2A` jargon):
    - **Gate 1** ↔ **Tab ① 设计与总方案**（`01` 制片技术配置 / `02` 故事梗概与视觉画风 / `03` 节奏曲线与高光时刻 / `04` 角色定妆与定音方案 / `05` 配乐分段规划 / `06` 导演级分镜明细）
    - **Gate 2A & 2B** ↔ **Tab ② 定妆、定音与关键帧**（`01` 角色定妆与定音 / `02` 背景音乐定调 / `03` 逐镜关键帧与音频驱动）
    - **Gate 3 (Stage 1 / 2 / 3)** ↔ **Tab ③ 渲染进度**（`01` 背景音乐实时试听 / `02` 角色声纹锚点试听 / `03` 分镜视频实时预览）
    - **Gate 4** ↔ **Tab ④ 成片交付与账单**
  - **System-Configured TTS (`studio_generate_tts`)**: Whenever a work uses `audio.mode: "local_tts"` or `cast[].voice_provider: "local_tts"`, call `studio_generate_tts(work_id)` (automatically uses the user's TTS provider configured in Studio Settings: Edge TTS / Google Gemini TTS / Google Cloud TTS / OpenAI-compatible / offline fallback, and auto-calibrates shot durations to real speech length).
  - **Always paste that clickable URL directly in your reply to the user** so they can review live SSE progress, listen to BGM/voices, watch `compare.mp4`, or submit inline shot reroll feedback from their browser.
  - **Template Library & Independent Global Assets (`studio_list_templates`, `studio_list_assets`, `studio_attach_asset`, `studio_import_work_assets`)**:
    - Call `studio_list_templates(kind?)` to inspect all built-in + user SQLite templates (`image_styles`, `video_styles`, `workflow_templates` with ComfyUI API JSON + dynamic `params`, and `quality_presets`), then apply `video_style_id` / `workflow_template_id` / `workflow_params` / `quality_preset` on shots via `studio_update_storyboard`.
    - Call `studio_list_assets(kind?)` to browse standalone `cast` (including `bound_voice`), `voice`, `bgm`, `scene`, and `prop` assets in `data/frameforge.db`; call `studio_attach_asset(work_id, asset_id)` to reference a global asset directly in a work, or `studio_import_work_assets(work_id, items, link?)` to extract work items into the Global Asset Library.
  - **Episodic Series & Shared Asset Library (`studio_list_series`, `studio_create_series`, `studio_promote_work_to_series`, `studio_get_series`, `studio_create_next_episode`, `studio_sync_series_assets`)**:
    - Promote any approved standalone work into Episode 1 of a Series (`studio_promote_work_to_series`) to extract its cast portraits, locked `.wav` voices, scenes, props, and frozen `style_anchor` into `series/<id>/assets/`.
    - Start Episode N+1 with `studio_create_next_episode(series_id)` (automatically inherits shared assets + reads `ledger.json` continuity/anti-repetition log so cast faces & voices never drift across episodes).
    - If `series_sync.status == "outdated"` on an episode work, call `studio_sync_series_assets(work_id)` before Gate 2/3.
- If `frameforge-studio` MCP is not installed, fall back seamlessly to local `preview.py` static `output/studio.html`.

---

## Gate 1: Requirements Clarification & Design Sign-Off (0 CU)

Before writing `storyboard.json` or generating any images, identify ambiguities and use `ask_question` with `(Recommended)` defaults to align:
1. **Aspect Ratio**: `9:16` vertical (short-form, recommended) vs `16:9` horizontal
2. **Visual Style**: e.g. comedic 3D, Pixar 3D, 2D anime, flat explainer (HyperFrames/Remotion)
3. **Duration & Shot Count**: e.g. 30–35s (5–6 shots), 45s (6–8 shots), 2–3 min (15–22 shots)
4. **Voice / Audio Mode**: `native_h3` (emotional drama, recommended) / `local_tts` (explainers) / `source_audio` (remake)
5. **Subtitle Mode & Alignment (`audio.subtitle_mode` / `audio.subtitle_align`)**:
   - `subtitle_mode`: `bilingual` (双语 ASS 硬字幕 + 无字幕纯净母版 `final_clean.mp4`, recommended for foreign dialogue) / `single` (单语硬字幕) / `none` (无字幕)
   - `subtitle_align`: `whisper` (本地离线 `faster-whisper` `small` 模型已缓存于 `assets/models/whisper`，自动按真实开口毫秒对齐, recommended) / `script` (按剧本时间轴)
6. **Segmented / Global BGM Strategy (`bgm_segments[].provider`)**: Dynamically check what audio/music MCPs or skills the current agent has available, and let the user choose:
   - `agent_audio` (借用当前 Agent 环境里已可用的音频生成 MCP/Skill — **0 CU**，可在 Gate 2A 提前生成并试听；仅当检测到当前会话具备音频生成能力时列出给用户选择)
   - `colab_acestep` (云端 L4 Stage 1 用 ACE-Step 1.5 生成，与 H3 模型下载并行)
   - `local_catalog` / `local_file` (本地曲库匹配或自备音频)
   - none (纯原生配音与环境音效)
7. **Character Voice Strategy (`voice_provider`)**: `bootstrap_first` (Stage 2 棚录英文/中文样句并提前拉回 Tab ③ 试听，务必为每个角色填写匹配对白语言的 `voice_sample_line`, recommended) / `agent_audio` (借用当前 Agent 已可用的语音/TTS MCP/Skill 在 Gate 2A 零 CU 预生成) / `local_file` / `local_tts`
8. **Key Story Climax / Reference Assets**: If known characters are involved, verify references or ask if user has official portraits

After user confirms:
- **Mandatory 1–2s Sub-Beat Global Story & Visual Timeline (`storyboard.story_timeline` + `shots[].timeline_beats[]`)**: Populate `storyboard.story_timeline` with a vivid Chinese plain-text timeline broken down to **1–2s variable-length sub-beats** (use `1s` beats like `00:00–00:01` for sharp impacts/dodges/reactions and merged `2s` beats like `00:01–00:03` for combos/dialogue; every 6–8s shot MUST have **>= 4 sub-beats** with visible reversals/framing shifts so no shot repeats one monotonous action for 8s). Also mirror each shot's sub-beats into `shots[].timeline_beats[]` (`[{"start_sec": 0, "end_sec": 1, "camera_zh": "...", "action_zh": "..."}]`) AND translate them 1-to-1 into explicit `From X.XX to Y.YY seconds` clauses inside `shots[].prompt`! Paste this full plain-text 1–2s timeline directly in your chat reply.
- Write `works/<work_id>/storyboard.json` (validated via `python <SKILL_DIR>/scripts/video_md.py validate --storyboard works/<work_id>/storyboard.json`). Do NOT write a redundant `VIDEO.md` file by default (Markdown is on-demand export only).
- If `frameforge-studio` MCP is connected, call `studio_start_review(work_id, gate="gate_1_design", duration_sec=0)`, share its clickable deep-link (`?tab=design`), launch `doorbell_watch_cmd`, and wait for the user to either edit the timeline/storyboard & click **"🚀 提交修订并唤醒 Agent"** or click **"✅ 无意见，确认通过进入下一步"**.

---

## Gate 1: Director Blueprint & Style Selection Sign-Off (0 CU)

- **Let the User Pick Visual & Video Styles in Studio Web UI**: Before locking `storyboard.json`, direct the user to FrameForge Studio (`#/recipes` → `🎨 生图风格库` & `🎬 生视频风格与画质`, or directly inside Tab ① `设计与总方案` / per-shot cards) to choose:
  1. A global **Image Style Template** (`style_template_id`, e.g. `hollywood_35mm_film`, `shinkai_luminous_anime`, `ue5_cinematic_3d`, or `none` for freeform);
  2. A default **Cloud Quality Preset** (`render_options.quality_preset`: `balanced_cinema` (**Default Recommended**: native `1344×768` 1.03 MP + sparse 0.2, 90–93% official 768p parity) / `official_hq_768p` (official `pruned_int8_convrot` + Turbo v4 LoRA full dense, 95–98% parity) / `action_hq` (10-step dense) / `fast_preview` (0.6 MP drafting), overridable per shot);
  3. Optional per-shot **Video Style Template** (`shots[].video_style_id`, or `none` to let the Director write freely).
- **Mandatory MiniMax-H3 Official `H3-Context-IR` Spec (`references/h3-prompt-spec.md`, `h3-ir-base-en.txt`, `h3-ir-ref-en.txt`) & "Inspect-Keyframe-Before-IR"**: Whether the user picks a style template OR chooses **"No Fixed Style (`none`)"**, ALWAYS read and strictly follow `references/h3-prompt-spec.md` + `h3-ir-base-en.txt` (3-section I2VA/T2VA/FL2VA) / `h3-ir-ref-en.txt` (6-section Ref2VA). **Crucially, after Gate 2B keyframes & cast portraits are approved and BEFORE entering Gate 3 Colab rendering**, inspect each generated keyframe with `read_file` and refine `shots[].prompt` into full `H3-Context-IR` format (including exact visible composition, foreground/background details, second-level beats, `overall_soundscape`, and `non_diegetic_music`).

---

## Universal 3-Tier Pluggable Provider Matrix (Present Choices to User in Gate 1)

Every one of the 5 media layers supports the same 3 tiers — **Local source** / **Current Agent's dynamically discovered MCPs, Skills, or Subagents** / **Built-in FrameForge engines**. Never hardcode or assume a specific vendor tool name: in Gate 0/1, inspect what image, audio/TTS/music, or video tools/MCPs/skills are currently available in your own runtime, and present them to the user as `agent_*` choices.

| Layer | Local Source | Current Agent Capability (`agent_*`, 0 CU) | Built-in Engines (User Chooses) |
| :--- | :--- | :--- | :--- |
| **1. Character Voice / TTS** (`cast[].voice_provider`) | `local_file` | `agent_audio` (any TTS/voice MCP or skill available to the current agent) | `bootstrap_first` (Colab L4 Stage 2 studio) / `local_tts` / `none` |
| **2. Cast Portraits** (`cast[].image_provider`) | `local_file` | `agent_image` (any image-generation tool/subagent/MCP available to the current agent) | `colab_image` |
| **3. Keyframes / Transition Frames** (`shots[].image_provider`) | `local_file` | `agent_image` (any image-generation tool/subagent/MCP available to the current agent) | `colab_image` / `none` (`motion_extend` / `video_drive`) |
| **4. Global / Segmented BGM** (`bgm_segments[].provider`) | `local_file` / `local_catalog` | `agent_audio` (any music/audio-generation MCP or skill available to the current agent) | `colab_acestep` (L4 Stage 1 ACE-Step 1.5) / `source_audio` / none |
| **5. Video Generation** (`shots[].video_provider`) | `local_clip` / `image_kenburns` | `agent_video` (any video-generation MCP or skill available to the current agent) | `colab_h3` (`ref2va`/`motion_extend`/`video_drive`) / `hyperframes` / `remotion` / `blender_3d` |

---

## Gate 2A: Character, Pre-Boot Audio (Voice & BGM) Sign-Off (0 CU)

- **Never generate all shot keyframes or boot Colab L4 before Gate 2A assets are approved.**
- **Batch Cast Prompting & Multi-Angle Sheet Modes (Default for Single Works & Series Alike)**: Author all cast visual descriptions in one coherent pass (sharing proportions, line weight, and `style_anchor`). Even for standalone single works, generate a **multi-angle turnaround sheet** (`cast/<id>_sheet.jpg` in `sheet_path`) alongside a clean text-free portrait (`cast/<id>.jpg` in `image_path` for H3 `ref_images`):
  - `sheet_mode: "standard"` (default): clean front/side/back 3-view sheet (`cast/<id>_sheet.jpg`) + clean single portrait (`cast/<id>.jpg`).
  - `sheet_mode: "deluxe"`: full multi-panel character sheet (main portrait + 3-view + expressions + outfit details + palette) saved to `cast/<id>_sheet.jpg` (`sheet_path`), paired with a clean text-free single portrait in `cast/<id>.jpg` (`image_path`) strictly for H3 `ref_images` so labels/borders never leak into video.
  - Optional `cast_lineup_path` (`cast/lineup.jpg`): side-by-side multi-character height & style lineup sheet for multi-character shots.
  - Outfit / injury **variations** (`cast[].variations[]`): mutate from the base portrait via targeted edit (`keep face/hair identical, change only ...`) and reuse the same character voice.
- **Mandatory Bilingual `*_zh` Mirroring**: Whenever you author English model prompts or director fields in `storyboard.json` (`style_anchor.description`, `cast[].description`, `cast[].voice_prompt`, `scenes[].description`, `props[].description`, `bgm_segments[].description`, `shots[].prompt`, `shots[].keyframe_start_prompt`, `shots[].keyframe_end_prompt`, `shots[].camera`, `shots[].lighting`, `shots[].action_beats`, `shots[].sound_cues`, `shots[].continuity`), you **MUST** populate the matching `*_zh` Chinese field so the user can review and revise everything in Chinese in FrameForge Studio.
- **Unmanned Scenes & Key Props**: Generate empty-set scene references (`scenes/<id>.jpg`, strictly zero people/shadows) and clean-background plot-critical props (`props/<id>.jpg`, zero hands) when defined.
- **Pre-boot Voice (`local_file` / `local_tts` / `agent_audio`)**: place or generate audio samples in `works/<work_id>/cast/<id>_voice.wav`.
- **Pre-boot BGM (`local_file` / `local_catalog` / `agent_audio`)**: resolve or invoke the user's chosen local audio MCP/Skill available in the current agent session to save `works/<work_id>/bgm/<seg_id>.wav` (or `.mp3`) at **0 CU**.
- **Commercial Image-Gen Copyright Timeout Pitfall (`agent_image`)**: When invoking external commercial image-generation MCPs/tools, prompts containing well-known copyrighted IP names may trigger silent UI policy blocks and stall until a ~3-minute timeout. On the first timeout, immediately inspect for copyrighted IP keywords and offer the user two choices: (a) switch to an original inspired/redesigned visual variant, or (b) switch to built-in `colab_image`. For large batches (10+ keyframes), prefer resumable CLI batch execution over sequential UI calls.
- Refresh `output/studio.html` (`--tab storyboard`, and Tab 3 if BGM/voice audio was pre-generated) and **get explicit user approval of cast portraits, pre-boot voices, and pre-boot BGM BEFORE moving to Gate 2B / booting Colab L4**.

---

## Gate 2B: Shot Keyframes & Continuity Review (0 CU)

- **Multi-Shot Continuous Groups (`shot_groups[]` — Long-Take / Oner Previs)**:
  - For a 20–60s continuous one-take split into multiple 8–10s sub-shots, define an optional `shot_groups[]` entry (`id`, `title`, `mode: "continuous_oner"`, `previs_master_video: "groups/<gid>/master_previs.mp4"`, `auto_chain_continuity: true`) and assign `group_id` on each member shot.
  - Dispatch the entire 30s white-model previs as ONE task (`studio_create_task(work_id, kind="threejs_previs", group_id=...)`), then slice the master previs video into per-shot `drive.mp4` clips & lock continuity (`prev_tail` + `transition_out="continue"`) in one click via Studio or `POST /api/works/<wid>/groups/<gid>/slice-previs`.
- **Three Shot-Continuity & Keyframe Patterns (Pick per shot as needed)**:
  1. **Independent First + Last Frame (`fl2va` or `ref2va` + `keyframe_end_mode: "ai_generate"`)**: Only for standalone shots or full scene-change transitions that need a custom closing frame — generate BOTH `shots/<sid>/keyframe_start.jpg` and `shots/<sid>/keyframe_end.jpg`.
  2. **Runtime Tail-Frame Extend (`h3_mode: "motion_extend"`, `keyframe_start_mode: "prev_tail"`)**: For strongly continuous same-scene shots, do **NOT** pre-draw `keyframe_start` for the next shot — `official_proxy_runner.py` automatically extracts the previous shot's actual last video frame at runtime and feeds it as the next shot's opening frame.
  3. **Continuous-Shot Next-Start Bridge (MANDATORY default for continuous pre-drawn shots, 0 extra images)**: Whenever two adjacent shots are **continuous (non-scene-change, long-take split)** and both opening frames are pre-drawn, you **MUST** set the earlier shot's `keyframe_end_mode: "next_start"` and `keyframe_end: "shots/<next_sid>/keyframe_start.jpg"` (NEVER generate a separate redundant end frame!), **AND** you **MUST** explicitly describe in the earlier shot's `action_beats.end` and the final `1.0–1.5s` of its `prompt` how the characters and camera smoothly evolve into the **next shot's exact opening scene/pose/framing** (text + visual double lock).
- **I2V Continuity & Multi-Character Rules (Prevent "Disappearing Characters" Bugs)**:
  1. **Keyframe = `t=0.0s`**: The shot prompt's `0.0s` action MUST start strictly from the exact character count, positions, and framing shown in `keyframe_start.jpg`. Never ask the model to act out events *before* the keyframe or abruptly drop characters.
  2. **No internal hard-cuts in multi-character (3+) shots**: When 3 or more characters share the frame, do NOT write `[Shot 1] -> [Shot 2]` internal angle cuts inside one shot (H3 frequently drops characters across internal cuts). Use a single continuous camera move (e.g., slow push-in or gentle follow) and explicitly state that all characters remain in frame throughout.
  3. **Split shots for cast/scene changes**: If a beat genuinely requires switching from 1 character to 3 characters (or changing locations), split it into two separate shots and pass only the on-screen characters in each shot's `cast_refs`.
- **Same-scene merge rule**: Keep continuous same-scene dialogue/laughter (<= 15s, same character group) inside a **single shot** rather than splitting into short 5s clips (prevents voice discontinuity).
- **Multi-character voice slot binding (`Audio 1` / `Audio 2` / `Audio 3`)**: Cloud `run_local.py` attaches `<cid>_voice.wav` to `ref_audios.ref_audio_0..2` in the exact order of `shot.cast_refs`. Whenever a shot has multiple speaking characters, explicitly bind each character in the prompt to its 1-indexed slot (e.g., `Naiwa speaks using the exact voice of Audio 1`, `Niulai speaks using the exact voice of Audio 2`).
- **MV Audio-Driven Lip-Sync**: When working on an MV, follow `references/mv-workflow.md` (`analyze-audio` → `slice-audio-guides`).
- Generate 9:16 / 16:9 keyframes (`shots/shot_XX/keyframe_start.jpg`) using approved cast portraits for every `ref2va` shot.
- For `motion_extend` shots (continuing past 15s or directly from previous ending frame), do **not** pre-draw a keyframe; they automatically extract the previous shot's tail frame + cast anchors.
- Refresh `output/studio.html` (`--tab storyboard`) and get user approval before provisioning Colab GPU.

---

## Gate 3: Multi-Engine Production & Live Progress

### Backend A: `google-colab-cli` (Panel-Free Cross-Agent Driver)
1. Record `start_cu`: `python <SKILL_DIR>/scripts/colab_cli_driver.py usage`.
2. Acquire L4 with built-in sniper retry queue:
   ```bash
   python <SKILL_DIR>/scripts/colab_cli_driver.py snipe --gpu L4 --session ff-job --interval 30 --max-attempts 60 --state-file works/<work_id>/sniper_state.json
   ```
3. Start background 4-minute keep-alive heartbeat daemon (mirrors `agy-colab-panel`):
   ```bash
   python <SKILL_DIR>/scripts/colab_cli_driver.py keepalive --session ff-job --interval 240 --pid-file works/<work_id>/keepalive.pid
   ```
4. Bootstrap L4 in 3 fast steps via `colab exec -s ff-job` (using `H3_L4_MODELS` from `<SKILL_DIR>/scripts/remote_bootstrap.py`), then upload assets & `run_local.py` via `colab upload -s ff-job`, start `/content/ff_work/run_local.py`, and pull completed Stage 2 voices (`cast/<id>_voice.wav`) & Stage 3 shots (`shots/shot_XX/raw.mp4`) via `colab download -s ff-job`, refreshing `output/studio.html` (Tab ③).

### Backend B: Dual-MCP (`colab` MCP + `agy-colab-panel-sniper`, Official Proxy Direct)
1. Call `agy-colab-panel-sniper` -> `colab_panel_overview` to record `start_cu`.
2. Call official `colab` MCP -> `create_runtime` (`VARIANT_GPU`, `L4`, `SHAPE_STANDARD`) and `create_session`.
3. Bootstrap L4 in 3 fast steps (prevents 3-minute MCP call timeouts, always use `start_new_session=True` on background daemons):
   - Step A: Preflight + ComfyUI + CUDA 13 PyTorch + `hf_xet` + `ComfyUI-H3-Motion-Context`
   - Step B1: Download H3 L4 4-piece models (~37 GB, ~120s) — **always use the exact `H3_L4_MODELS` list in `<SKILL_DIR>/scripts/remote_bootstrap.py`** (do not hand-type model filenames like `Minimax-h3_Singularity_x_10Eros-Max_PRISM_int8.safetensors`)
   - Step B2: Start headless ComfyUI on `127.0.0.1:8188`
4. Run official proxy upload **only AFTER Step A has cloned `/content/ComfyUI`** (uploading earlier returns HTTP 500 because `/content/ComfyUI/input/` does not exist yet; run with network access since it targets `prod.r.colab.dev`):
   ```powershell
   python <SKILL_DIR>/scripts/official_proxy_runner.py upload --work works/<work_id> --base <URL> --token <TOKEN>
   ```
   *(For single-shot reroll, pass `--only shot_XX [--seed N]`.)*
5. Launch `/content/ff_work/run_local.py` on Colab via `execute_code` (`start_new_session=True`).
6. Run local live sync & progress updater:
   ```powershell
   python <SKILL_DIR>/scripts/official_proxy_runner.py sync --work works/<work_id> --base <URL> --token <TOKEN>
   ```
   Every completed shot is immediately downloaded to `shots/shot_XX/raw.mp4` and `output/studio.html` (Tab 3) is refreshed automatically.

### Optional Local Parallel Subagent Editing
- If multiple shots require complex `edit_prompt` post-editing, Remotion/HyperFrames motion graphics, or custom overlays, **present the shot task list and ask user consent first** before spawning parallel subagents (each isolated to `works/<work_id>/shots/shot_XX/`).

### Stage 1 (Parallel BGM) → Stage 2 (Voice) → Gate 3.2 (2-Min Cloud Audio Hot-Review) → Stage 3 (Shots)
*(If all BGM & voices were already prepared and approved in Gate 2A via `local_*` or `agent_audio`, skip directly to Stage 3 Video Shot Rendering with zero wait!)*

Whenever a work needs **cloud-generated** Stage 1 AI BGM (`bgm_segments[].provider == "colab_acestep"`) OR Stage 2 Voice Bootstrap (`cast[].voice_provider == "bootstrap_first"` with no local wav):
1. **Overlap Stage 1 BGM with Step B1 H3 Model Download (0s extra wall time)**:
   - After Step A clones `/content/ComfyUI`, run `upload --phase audio` right away.
   - If any `colab_acestep` BGM segment is needed, launch `/content/ff_work/run_bgm.py` in a short-lived subprocess **in parallel while Step B1 downloads the 37 GB MiniMax-H3 models** (network I/O overlaps GPU BGM generation; once `run_bgm.py` exits, Linux/CUDA reclaims 100% VRAM before ComfyUI loads MiniMax-H3!).
2. **Run Stage 2 Voice Bootstrap (`--phase audio`)**:
   - After Step B2 starts ComfyUI, launch `/content/ff_work/run_local.py` (with `phase="audio"`) and `sync` — downloads all generated `bgm/<seg_id>.wav` and `cast/<cid>_voice.wav` locally and refreshes Studio (**Tab 3** now plays both Stage 1 BGM and Stage 2 Voices live!).
3. **Gate 3.2: Audio Hot-Review Window (Max 2-Min Auto-Continue)**:
   - Notify the user that Stage 1 BGM and/or Stage 2 Voice anchors are ready to preview in **Tab 3**, and schedule a **2-minute auto-continue timer**:
     `schedule(DurationSeconds: 120, TimerCondition: "any", Prompt: "Gate 3.2 2-minute audio hot-review timeout reached: automatically proceed to Stage 3 video shot rendering")`
   - **If 2 minutes pass with no reply** → timer fires → **automatically proceed to Stage 3** (`upload --phase shots` → launch `run_local.py` → `sync`).
   - **If user replies "继续 / 没问题"** → immediately proceed to Stage 3.
   - **If user replies "再等 X 分钟"** → reschedule timer for X minutes.
   - **If user requests BGM or voice changes** → update `bgm_segments` description/mood or `cast.voice_prompt`/`voice_sample_line` → hot-reroll ONLY the target audio (`upload --phase audio --only-bgm <seg_id>` or `--only-voice <cid>` → launch `run_local.py` → `sync`) → refresh Tab 3 → **re-enter Gate 3.2** (another 2-min window).
4. **Gate 3.3: Representative-Scene Single-Shot Gate (Default ON, Max 2-Min Hot-Review)**:
   - Unless the user explicitly disabled `render_options.representative_gate: false`, **DO NOT batch-render all shots at once**.
   - First render ONLY the shot marked `representative: true` (defaulting to the climax shot if none is marked): `upload --phase shots --only <rep_shot>` → launch `run_local.py` → `sync` (~1.5–2 min on warm L4).
   - Notify the user with the clickable Studio Tab 3 / Timeline link to inspect that single shot's style, cast likeness, voice, and motion, and schedule a **2-minute auto-continue timer**:
     `schedule(DurationSeconds: 120, TimerCondition: "any", Prompt: "Gate 3.3 2-minute representative-shot preview timeout reached: automatically proceed to batch-render remaining shots")`
   - **If 2 minutes pass with no reply or user approves** → proceed to Step 5 (batch-rendering remaining shots; resume automatically skips the approved representative shot).
   - **If user flags issues** → adjust prompt/style/seed/keyframe on the warm L4, hot-reroll ONLY `<rep_shot>`, and re-enter Gate 3.3.
5. **Stage 3 Remaining Video Shots (`--phase shots`)**:
   - Run `upload --phase shots --config-only` (assets are already on Colab from Gate 3.3, so `--config-only` finishes in <2s instead of re-uploading 20+ MB of keyframes; omit `--config-only` only if new images/audio were added), launch `run_local.py`, and run `sync` to pull every completed shot live into Studio Tab 3 & the Multi-Track Timeline (where the user can immediately play all rendered shots back-to-back without waiting for FFmpeg).

---

## Gate 3.5: Pre-Shutdown Hot Review & Warm Reroll Window (Default 2-Min Sliding Auto-Timeout, Max 5-Min Extend)

**Do NOT immediately delete the L4 runtime the instant Gate 3 finishes.** While the L4 GPU and loaded ComfyUI models are still warm in VRAM (avoiding a ~2.5 min cold re-bootstrap if a shot needs fixing):

1. Call `studio_start_review(work_id, gate="gate_3_5", duration_sec=120)` (or refresh `output/studio.html --tab progress`) and notify the user that all shots are now playable in Tab ③ & the Multi-Track Timeline, and **L4 is being held warm for 2 minutes** (extendable up to 5 min, or click「先关机，慢慢改」to release GPU immediately).
2. Schedule a **2-minute safety auto-timeout** using the `schedule` tool (`DurationSeconds: 120`, `TimerCondition: "any"`, `Prompt: "Gate 3.5 2-minute hot-review timeout reached: check studio_check_review and either wait/execute revisions or immediately release L4 GPU and proceed to Gate 4"`), then stop calling tools and wait:
   - **If the user confirms all shots look good** → immediately release L4 and proceed to **Gate 4**.
   - **If the user asks for more review time** (e.g. "再等 2 分钟", max 5 min) → schedule a new timer for the requested duration and keep waiting.
   - **If the user flags specific shots with feedback** (e.g. `shot_06` 切人了) → update `storyboard.json` prompt/seed (and keyframe if needed) → run **warm hot-reroll** on the SAME live L4 runtime (**0s bootstrap, 0s model reload**):
     - Dual-MCP: `upload --only shot_XX --config-only` (or omit `--config-only` if keyframe/audio changed; resets remote `state.json`, skips Stage 2 voices & untouched shots) → launch `run_local.py` → `sync`
     - `colab-cli`: `colab upload` updated `storyboard.json` & `job_config.json` → `colab exec` `run_local.py` → `colab download` updated `raw.mp4`
     - Refresh Tab ③ and **re-enter Gate 3.5** with a fresh 2-minute hot-review timer!
   - **If 2 minutes pass with no new revisions or user reply** → the safety timer fires automatically → **immediately release L4** (preventing idle CU burn) and proceed to **Gate 4**.

---

## Gate 4: Release GPU, Post-Process, Full Cost Report & Review Loop

1. **Immediately release L4 & verify `0 CU/h`**:
   - **Backend A (`colab-cli`)**: run `python <SKILL_DIR>/scripts/colab_cli_driver.py stop --session ff-job --pid-file works/<work_id>/keepalive.pid` (stops keep-alive, runs `colab stop`, and parses `colab usage` to verify `active_runtimes == 0` and capture `end_cu`).
   - **Backend B (Dual-MCP)**: call `colab` MCP -> `delete_runtime(allowMissing: true)` AND call `agy-colab-panel-sniper` -> `colab_panel_overview(manual: true)` to verify `active_runtimes == 0`, `hourly_rate == 0`, and capture `end_cu`.
2. Run local post-processing (zero-drift A/V sync concat with 25ms edge micro-fades, segmented BGM with ducking, ASS hard subtitles + `final_clean.mp4` + SRT, and offline `faster-whisper` speech alignment when `subtitle_align: "whisper"`):
   ```powershell
   python <SKILL_DIR>/scripts/postprocess.py --work works/<work_id>
   ```
   *(Supports CLI overrides `--subtitle-mode bilingual|single|none` and `--align whisper|script`.)*
3. Write standardized full cost report & refresh Tab 4:
   ```powershell
   python <SKILL_DIR>/scripts/cu_report.py --work works/<work_id> --runtime <RUNTIME> --start-cu <START> --end-cu <END> --bootstrap-sec <SEC>
   ```
4. Present `output/studio.html` (Tab 4), `output/final.mp4`, and the full cost breakdown to the user. If any shot needs changes, reroll only that shot (`--only shot_XX`) and re-run `postprocess.py`.

---

## Multi-Agent Specialist Handoff & Doorbell Wakeup (`frameforge-worker` MCP)

When delegating specialized production tasks (e.g., Three.js / Blender 3D white-model previs, keyframes, vector overlays) to an external or specialist subagent (such as a Blender MCP agent), register the standalone minimal **`frameforge-worker`** MCP server for the worker agent instead of exposing full Director/Studio admin tools:

```json
{
  "mcpServers": {
    "frameforge-worker": {
      "command": "python",
      "args": ["<FRAMEFORGE_REPO>/studio/mcp/worker_server.py"]
    }
  }
}
```

- **Worker MCP (`frameforge-worker`)** exposes ONLY 6 tools: `worker_register` (channel registration + optional HTTP Webhook `callback_url`), `worker_list_tasks`, `worker_claim_task`, `worker_submit_task`, `worker_wait_for_task`, and `worker_get_brief`. Supported specialist task kinds are strictly white-model previs (`threejs_previs`, `blender_3d`).
- **Director MCP (`frameforge-studio`)** exposes 4 relay tools: `studio_create_task`, `studio_list_tasks`, `studio_review_task`, and `studio_wait_task_update`.
- **Zero-Token Active Wakeup & Persistent Cursor Checkpoints (Unified for Tasks AND User Review Gates)**:
  - **Persistent Event Log + Per-Channel Cursor**: Studio persists doorbell events and per-`listener_id` cursors (`director:<work_id>` / `worker:<agent_name>`) to disk. If an agent closes its watcher while working (or Studio restarts), reconnecting with the same `--listener-id` immediately replays all missed events with zero data loss.
  - **Bidirectional Review Gates**: User clicks in Studio («提交本轮修订并唤醒导演», «结束审查并继续», «先关机暂停») immediately ring the Director Doorbell (`review_submitted` / `review_ended` / `review_shutdown`), waking `doorbell_watch.py --role director --work <work_id> --listener-id director:<work_id> --max-wait 120` in <1s instead of waiting out the full 2 minutes!
  - **Option A (Background Doorbell Watcher — 0 tokens)**: Launch `python <FRAMEFORGE_REPO>/studio/mcp/doorbell_watch.py --role worker --agent <name> --kinds threejs_previs,blender_3d --listener-id worker:<name>` (or `--role director --work <work_id> --listener-id director:<work_id>`) as a background task.
  - **Option B (Server Webhook Push)**: Register `worker_register(agent_name, kinds=["threejs_previs", "blender_3d"], callback_url="http://...")` so Studio actively HTTP POSTs task assignments & revision feedback directly to the external agent gateway.
