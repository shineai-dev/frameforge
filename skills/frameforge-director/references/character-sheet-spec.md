# Deluxe Multi-Panel Character Sheet Spec (`sheet_mode: "deluxe"` / `"deluxe_sheet"`)

When a cast member in `storyboard.json` has `sheet_mode: "deluxe"` (or `"deluxe_sheet"`, recommended default for lead characters in original dramas & series), generate a **magazine-grade 3:4 vertical high-resolution multi-panel character design sheet** (`cast/<cid>_sheet.jpg`) instead of a plain 3-view turnaround.

## Visual Reference Layout
If available locally, pass `<data_root>/templates/media/deluxe_character_sheet_example.jpg` (accessible in Studio at `/api/template-media/deluxe_character_sheet_example.jpg`) as the **layout composition reference** (copying ONLY the clean editorial multi-panel grid structure, never the reference character's face or costume).

## Mandatory 4-Zone Grid Structure (3:4 Vertical Portrait, High-Res)
1. **Top-Left Hero Panel + Nameplate**:
   - Large 3/4 editorial hero portrait showcasing the character's signature aura, hair, and primary outfit;
   - Clean typography block below it: Character Name (Chinese + optional English subtitle) + 2–3 core visual traits.
2. **Top-Right 6-Angle Pose Grid (2 rows × 3 cols)**:
   - Row 1: **正面 (Front)**, **侧面 (Side Profile)**, **背面 (Back)** — crisp orthographic costume & hair consistency;
   - Row 2: **四分之三侧面 (3/4 View)**, **全身站姿 (Full-Body Standing)**, **特征姿态 (Signature Action / Seated Pose)**.
3. **Middle Row — Close-Ups + 4-Expression Matrix**:
   - **面部特写 (Face Close-Up)** & **眼眸特写 (Eye Macro)**;
   - **服饰材质与纹饰微距 (Fabric / Armor / Embroidery Macro)** & **标志配饰或兵器特写 (Signature Accessory / Weapon Detail)**;
   - **表情参考 2×2 四宫格 (4 Core Expressions)**: tailored to the character's personality (e.g., calm gaze / subtle smile / fierce glare / surprised or laughing).
4. **Bottom Info Strip (4 Columns)**:
   - **角色设定文字卡** (age, height, build, key facial & costume notes);
   - **体型比例尺** (head-to-body ratio & silhouette);
   - **主色卡 (Color Swatches)** (4–5 exact palette strips with material labels);
   - **常用场景光线 3 格测试 (3 Lighting Tests)**: e.g., Natural Window Light / Warm Candlelight or Firelight / Dramatic Cold Rim-Backlight.

## Prompt Skeleton (English, Append Character Anchor & Style)
```text
Editorial luxury character design sheet in 3:4 vertical aspect ratio on clean warm-ivory studio layout background, matching the frozen visual style: <STYLE_ANCHOR>.
Subject: <CHARACTER_DESCRIPTION>.
Structured multi-panel layout:
- Top-left: large cinematic hero portrait of the character with clean minimalist title block below showing "<NAME>".
- Top-right (2x3 grid): 6 full/half-body turnaround & pose views labeled neatly — Front view, Side profile, Back view, 3/4 view, Full-body standing pose, and Signature dynamic/seated pose — strictly maintaining identical face, hair, and costume details across all 6 panels.
- Middle row: 4 crisp macro detail panels (Face close-up, Eye detail close-up, Costume fabric/armor texture macro, Signature accessory/weapon detail) beside a 2x2 Expression Reference grid showing 4 distinct facial expressions matching the character's personality.
- Bottom bar: compact Character Spec summary, Full-body proportion guide, 5-swatch Primary Color Palette, and 3-panel Lighting Test (Window daylight, Warm practical/candlelight, Dramatic side-backlight).
Ultra-sharp studio photography/CG quality, cohesive lighting, consistent facial identity across every single panel, clean crisp layout margins.
```
