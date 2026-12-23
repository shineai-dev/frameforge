---
name: frameforge-director
description: End-to-end director workflow for FrameForge multi-engine video creation (short dramas, explainers, and video remakes). Use whenever creating, planning, rendering, rerolling, or post-processing a video work inside the frameforge repository.
---

# FrameForge Director Skill

Follow this strict **5-Gate Production Workflow** (preceded by **Gate 0 Preflight**) for every video work under `works/<work_id>/`.
Single source of truth is **`storyboard.json`** (`VIDEO.md` and `output/studio.html` are generated views).

> **Path Note**: All helper scripts live inside this skill's own `scripts/` directory, and schema/workflow/setup templates live inside `references/`. In the commands below, `<SKILL_DIR>` is the directory containing this `SKILL.md` (e.g. `skills/frameforge-director` when running inside the FrameForge repo, or your agent's installed skill directory when installed via `npx skills add`).

---

## Gate 0: Environment, Dual-MCP & Optional Feature Preflight (0 CU)

Before starting Gate 1 on any new session, verify dependencies so the user never hits mid-run failures:
1. **Check Dual-MCP Availability**:
   - Call `colab` MCP (`get_subscription` or `list_runtimes`) to verify official Google Colab MCP is connected and OAuth-authenticated.
   - Call `agy-colab-panel-sniper` MCP (`colab_panel_overview`) to verify the Colab Compute Panel is connected and can read CU balance.
   - **If either MCP is missing, failed, or unauthorized**: STOP and clearly tell the user which MCP is missing/unauthenticated, and point them directly to `references/SETUP_GUIDE.md` (Section 2.1 for `agy-colab-panel`, Section 2.2 for Google official Colab MCP OAuth setup). Note that Antigravity is the primary supported client; other MCP agents require adapting the panel MCP or managing CU monitoring manually.
2. **Check Optional Local Speech Alignment (`faster-whisper`)**:
   - During Gate 1, explicitly ask the user whether to enable **local `faster-whisper` millisecond subtitle alignment** (`audio.subtitle_align = "whisper"` vs `"script"`).
   - Explain clearly that it is **optional**: enabling it for the first time requires installing `faster-whisper` (`pip install faster-whisper`) and downloading one offline INT8 model into `<SKILL_DIR>/assets/models/whisper/` (`base` ~145 MB or `small` ~480 MB, recommended), after which it runs 100% offline on CPU in a few seconds. If the user prefers not to install/download it, set `audio.subtitle_align = "script"` and proceed smoothly.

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
6. **Segmented BGM Strategy**: `local_catalog` / `colab_acestep` (AI-generated per segment) / none (native SFX & voice only)
7. **Character Voice Strategy (`voice_provider`)**: `bootstrap_first` (Phase 0 棚录英文/中文样句并提前拉回 Tab 3 试听，务必为每个角色填写匹配对白语言的 `voice_sample_line`, recommended) / `local_file` / `local_tts`
8. **Key Story Climax / Reference Assets**: If known characters are involved, verify references or ask if user has official portraits

After user confirms:
- Write `works/<work_id>/storyboard.json` (validated via `python <SKILL_DIR>/scripts/video_md.py validate --storyboard works/<work_id>/storyboard.json`)
- Render `VIDEO.md` (`python <SKILL_DIR>/scripts/video_md.py render --storyboard works/<work_id>/storyboard.json --out works/<work_id>/VIDEO.md`) and `output/studio.html` (`python <SKILL_DIR>/scripts/preview.py --work works/<work_id> --tab design`)
- Present `output/studio.html` (Tab 1) for sign-off.

---

## Gate 2A: Character & Voice Bible Sign-Off (0 CU)

- **Never generate all shot keyframes before cast portraits are approved.**
- Generate or ingest user-provided cast portraits into `works/<work_id>/cast/<id>.jpg`.
- If `voice_provider` is `local_file` or `local_tts`, place audio samples in `cast/<id>_voice.wav`.
- Refresh `output/studio.html` (`--tab storyboard`) and wait for explicit user approval of cast look & voice strategy.

---

## Gate 2B: Shot Keyframes & Continuity Review (0 CU)

- **Same-scene merge rule**: Keep continuous same-scene dialogue/laughter (<= 15s) inside a **single shot** using multi-beat `[Shot 1]`/`[Shot 2]` timeline prompts rather than splitting into short 5s clips (prevents voice discontinuity).
- **Multi-character voice slot binding (`Audio 1` / `Audio 2` / `Audio 3`)**: Cloud `run_local.py` attaches `<cid>_voice.wav` to `ref_audios.ref_audio_0..2` in the exact order of `shot.cast_refs`. Whenever a shot has multiple speaking characters, explicitly bind each character in the prompt to its 1-indexed slot (e.g., `Naiwa speaks using the exact voice of Audio 1`, `Niulai speaks using the exact voice of Audio 2`).
- Generate 9:16 / 16:9 keyframes (`shots/shot_XX/keyframe_start.jpg`) using approved cast portraits for every `ref2va` shot.
- For `motion_extend` shots (continuing past 15s or directly from previous ending frame), do **not** pre-draw a keyframe; they automatically extract the previous shot's tail frame + cast anchors.
- Refresh `output/studio.html` (`--tab storyboard`) and get user approval before provisioning Colab GPU.

---

## Gate 3: Multi-Engine Production & Live Progress

### Cloud Colab L4 Rendering (Default `colab_h3`, Official Proxy Direct)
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

---

## Gate 4: Release GPU, Post-Process, Full Cost Report & Review Loop

1. **Immediately release L4** via `colab` MCP -> `delete_runtime` (`allowMissing: true`).
2. Call `agy-colab-panel-sniper` -> `colab_panel_overview` to verify `active_runtimes == 0`, `hourly_rate == 0`, and capture `end_cu`.
3. Run local post-processing (zero-drift A/V sync concat with 25ms edge micro-fades, segmented BGM with ducking, ASS hard subtitles + `final_clean.mp4` + SRT, and offline `faster-whisper` speech alignment when `subtitle_align: "whisper"`):
   ```powershell
   python <SKILL_DIR>/scripts/postprocess.py --work works/<work_id>
   ```
   *(Supports CLI overrides `--subtitle-mode bilingual|single|none` and `--align whisper|script`.)*
4. Write standardized full cost report & refresh Tab 4:
   ```powershell
   python <SKILL_DIR>/scripts/cu_report.py --work works/<work_id> --runtime <RUNTIME> --start-cu <START> --end-cu <END> --bootstrap-sec <SEC>
   ```
5. Present `output/studio.html` (Tab 4), `output/final.mp4`, and the full cost breakdown to the user. If any shot needs changes, reroll only that shot (`--only shot_XX`) and re-run `postprocess.py`.
