# MiniMax-H3 Official Prompt Writing Specification (Standalone Reference)

> Distilled from MiniMax's official `h3-prompt-writing` specification (`base-en.txt` + `ref-en.txt`) and high-star ComfyUI H3 production practices. Read this file whenever authoring or revising `shots[].prompt` for MiniMax-H3 — whether applying a selected single-shot video style template or running in **"No Fixed Style (Freeform)"** mode.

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

## 4. High-Quality Single-Shot & Action/Fight Craft Rules

1. **Start at `t=0.00s` (Anchor First Frame)**: Shot 1's opening state MUST match `<Picture 1>`'s exact pose, count, and framing — or for fast action/fight shots, open **instantly mid-motion** with zero sluggish warm-up.
2. **Action Causality (Prevent "Floating / Tai-Chi" Motion)**: For every strike, grab, or physical interaction, specify **target + physical recoil/consequence + weight** (e.g., *"absorbs the impact with heavy recoil, stumbling backward, sparks/raindrops spraying outward"*).
3. **Second-by-Second Beat Pacing**: Break intense 5–8s action bursts into explicit sub-beats (`0.00-2.00s`, `2.00-4.00s`, `4.00-6.00s`) and include crisp motion descriptors (`fast shutter speed, crisp motion, realistic cloth and hair physics`).
4. **Match Cloud Quality Preset (`quality_preset`)**:
   - `fast_preview`: 6 steps (`res_multistep`, `0.4 MP`, sparse `0.2`) — cheapest for dialogue/drafting.
   - `balanced_cinema`: 8 steps (`er_sde`, `0.6 MP`, sparse `0.5`) — sharp cinematic drama/anime.
   - `action_hq`: 10 steps (`er_sde`, `0.75 MP`, sparse OFF) — crisp fast combat, weapons, and fluid long takes.
