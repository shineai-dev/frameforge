# MiniMax-H3 Official Prompt Writing Specification (Standalone Reference)

> Distilled from MiniMax's official `h3-prompt-writing` specification (full verbatim guides bundled alongside this file: `h3-ir-base-en.txt` for T2VA/I2VA/FL2VA/L2VA and `h3-ir-ref-en.txt` for full-reference Ref2VA) and verified by Colab L4 1344×768 A/B benchmarks (90–98% official 768p parity). Read this file AND the matching `h3-ir-*.txt` guide whenever authoring or revising `shots[].prompt` for MiniMax-H3 — whether applying a selected single-shot video style template or running in **"No Fixed Style (Freeform)"** mode.

> **MANDATORY "Inspect-Keyframe-Before-IR" Rule (Gate 2B → Gate 3)**: Once shot keyframes (`shots/<id>_start.jpg`) and cast portraits (`cast/<id>.jpg`) are generated and approved in Gate 2B, the Director Agent **MUST visually inspect each actual image via `read_file`** and rewrite `shots[].prompt` into full `H3-Context-IR` format anchoring the exact foreground/background composition, wardrobe colors, props, lighting, and spatial layout visible in the generated image. Never send short 2-sentence pre-keyframe drafts to MiniMax-H3!

---

## 1. Two Core Prompt Structures (Match the Shot's `h3_mode`)

### A. Base Modes (`fl2va` / `i2va` / `t2va`) — 3-Section Format

1. **First line = Alignment Instruction** (followed by one blank line):
   - **I2VA (1st frame only)**:
     `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.`
   - **FL2VA (first + last frame)**:
     `How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the S.SS-second mark of the target video.` *(Format `S.SS` to 2 decimals, e.g. `8.00`.)*
2. **Three Core Sections (exact names & order)**:
   ```text
   integrated_multimodal_description: [Shot 1] <Style>, <initial composition & subject anchored to Picture 1>, <camera motion>, <action timeline>, <dialogue/sound>...

   overall_soundscape: <1-4 English sentences summarizing ambient sound, physical foley, and non-verbal human sounds; do NOT repeat dialogue.>

   non_diegetic_music: <1-3 English sentences on instrumentation, tempo, rhythm, dynamics; use N/A if silent or BGM is mixed in post.>
   ```

### B. Full-Reference Mode (`ref2va` / `video_drive` / `motion_extend`) — 6-Section Format

Use when binding character sheets (`<Picture N>`), motion/previs reference videos (`<Video 1>`), or voice anchors (`<Audio 1..3>`). **All reference labels are 1-indexed** (`ref_image_0` → `<Picture 1>`, `ref_video_0` → `<Video 1>`, `ref_audio_0` → `<Audio 1>`):

```text
subject_definitions:
<Subject 1> is <character/object> whose appearance comes from <Picture 1> ...
<Picture 2> is the first frame of [Shot 1], showing ...
<Video 1> is the motion/choreography reference video ...
<Audio 1> is the voice-timbre reference for <Subject 1> (S1).

summary:
[reference generation] <1 short paragraph summarizing task type, subjects, and reference roles.>

retention_analysis:
<Subject 1> (appears in [Shot 1]): fully_preserved - exact face, hair, and wardrobe from <Picture 1>.
<Video 1> (motion/camera structure): attribute_transfer - physical choreography and pacing only (reject source background and actor identity).
<Audio 1>: reference - <Subject 1> (S1) follows <Audio 1>'s voice timbre and delivery.

detailed_description:
The target video is in <visual style, lighting, color palette>.
[Shot 1] <Rich, explicit, observable visual, camera, action, and dialogue timeline in English; 200-450 words for complex shots.>

overall_soundscape: <1-4 sentences on ambience & foley.>

non_diegetic_music: <Instrumentation/tempo or N/A.>
```

---

## 2. Official Camera Motion Triplet (One Dominant Move Per Shot)

Never stack contradictory camera moves (e.g., "orbit + fast push-in + whip pan") in a single 5–10s clip. Write ONE dominant move as natural English using **Motion Type + Amplitude + Speed**:

- **Motion Types (12 official terms)**:
  `Zoom In / Zoom Out` · `Push In / Pull Out` · `Pan Left / Pan Right` · `Truck Left / Truck Right` · `Tilt Up / Tilt Down` · `Pedestal Up / Pedestal Down` · `Arc Shot` · `Tracking Shot` · `Static Shot` · `Shake Slightly / Shake Strongly` · `POV` · `Roll Clockwise / Roll Counterclockwise`
- **Amplitude**: `with small amplitude` / `with large amplitude` (omit for medium)
- **Speed**: `at slow speed` / `at fast speed` (omit for normal)
- **Example**: *"The camera trucks right with small amplitude at slow speed as she lifts her gaze toward the rain-streaked window."*

---

## 3. Speakers, Dialogue, Voiceover & On-Screen Text

- **Stable Speaker IDs**: Assign `(S1)`, `(S2)`, `(S1,S2)` consistently across the shot. Keep non-speaking characters unnumbered.
- **Exact Dialogue Tag**: Place speaker description & delivery outside `<d>`, and put ONLY `[Language]` + verbatim original-language line inside `<d>`:
  `The young woman with a quiet, breathy voice (S1) says: <d>[Chinese] 我下一站下车。</d>`
- **Off-Screen Voiceover**: MUST use `says in an off-screen voiceover:` AND explicitly state lips remain closed:
  `The man (S1) says in an off-screen voiceover: <d>[Chinese] 那条路我一直记得。</d> while his lips remain completely closed.`
- **On-Screen Text**: Preserve visible signs/titles verbatim in English double quotes: `A red neon sign reading "营业中" glows above the doorway.`

---

## 4. Two Prompt Paradigms — Drama/Static vs High-Speed Action/Combat (Verified by Colab L4 A/B Benchmarks)

Never use one bloated template for every genre. Match the paradigm to the shot:

### Paradigm A: Drama / Dialogue / Rack-Focus / Static Composition
- Use full `h3-ir-base-en.txt` (3-section) or `h3-ir-ref-en.txt` (6-section) with **`lock_first_frame: true`** (default).
- Inspect `shots/<id>_start.jpg` with `read_file` and anchor rich foreground/background props, lighting, wardrobe colors, dialogue `<d>`, `overall_soundscape`, and `non_diegetic_music`.

### Paradigm B: High-Speed Action / Dual Combat / 360° Orbit VFX (`action-wuxia-oner` / `action_combat`)
- **Do NOT lock Frame 0 to a static deadlocked pose** (`lock_first_frame: false`): feed **2–3 clean multi-angle portraits per hero** (`cast[].extra_image_paths`, up to 6 `<Picture 1..6>` refs total, zero borders/text) into `MiniMaxH3ReferenceToVideo` so H3 opens with explosive forward momentum and fluid 360° camera orbit!
- **80% Focus Rule (Prevent Side-Quest Distractions)**: Keep the prompt tight, punchy, and **strictly focused on opponent-to-opponent combat trajectory + energy/flame/spark clash + single dominant camera orbit/tracking + final hero landing pose**. **NEVER** inject distracting environmental side-quests (e.g. "leaping onto bamboo and chopping stalks / admiring stone lanterns") or H3 will divert the fighters away from each other!
- **Verified 5-Beat Jianxin Combat Skeleton**:
  1. `(Style: 3D CGI animation / 2D traditional anime) Masterpiece, high quality, cinematic lighting.`
  2. `Subject:` Bind Hero A to `<Picture 1>, <Picture 2>, <Picture 3>` and Hero B to `<Picture 4>, <Picture 5>, <Picture 6>`.
  3. `Action:` Dynamic low-angle tracking shot → Hero A dashes forward with glowing weapon trail → Hero B executes sweeping flaming/energy counter-attack → Center-frame clash creating shockwave & sparks → Rapid 360° camera orbit as battle intensifies → Hero A lands gracefully while Hero B points weapon forward, both facing camera.
  4. `Environment:` High-contrast dramatic backdrop with floating embers (keep background simple so all attention stays on the fighters).

### Cloud Quality Presets (`quality_preset`, calibrated on Colab L4 24GB):
   - `fast_preview`: 6 steps (`res_multistep`, `0.6 MP` ~1024×576, sparse `0.2`) — ~2.5 min/5s shot, for Gate 3.3 rapid drafting/preview only.
   - `balanced_cinema` (**Default Recommended**): 8 steps (`er_sde`, **`1.03 MP` native `1344×768`**, `PRISM_int8`, sparse `0.2`) — ~5 min/5s shot (~8.6 min/8s), verified **90–93% official 768p parity** at 1.9× speed.
   - `official_hq_768p`: 8 steps (`res_multistep`, **`1.03 MP` native `1344×768`**, official `minimax_h3_ref2va_pruned_int8_convrot` + **`lightx2v Turbo v1.1 bf16`** + **`FP16 Video VAE`** + `BasicGuider`, optional `sparse_start_percent`) — verified **95–98% official 768p parity**, ideal for hero/combat climax shots.
   - `action_hq`: 10 steps (`er_sde`, **`1.03 MP` native `1344×768`**, sparse OFF) — ultra-crisp fast combat, weapons, and fluid long takes.
