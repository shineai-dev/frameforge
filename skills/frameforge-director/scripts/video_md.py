# -*- coding: utf-8 -*-
"""FrameForge VIDEO.md <-> storyboard.json bidirectional compiler & validator (stdlib only).

Usage:
  python pipeline/video_md.py render   --storyboard works/demo/storyboard.json --out works/demo/VIDEO.md
  python pipeline/video_md.py compile  --video-md   works/demo/VIDEO.md        --out works/demo/storyboard.json
  python pipeline/video_md.py validate --storyboard works/demo/storyboard.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_AUDIO_MODES = {"native_h3", "local_tts", "source_audio"}
VALID_IMAGE_PROVIDERS = {"agent_image", "colab_image", "local_file", "none"}
VALID_VIDEO_PROVIDERS = {
    "colab_h3",
    "colab_tela",
    "agent_video",
    "local_clip",
    "image_kenburns",
    "hyperframes",
    "remotion",
    "blender_3d",
}
VALID_H3_MODES = {"ref2va", "motion_extend", "video_drive", "fl2va"}
VALID_BGM_PROVIDERS = {"local_catalog", "colab_acestep", "colab_acemusic_flash", "agent_audio", "local_file"}
VALID_TRANSITIONS = {"cut", "continue", "dissolve", "crossfade", "fade_black", "flash_white", "l_cut"}
VALID_AUDIO_GUIDE_MODES = {"none", "slice_vocals", "slice_source_audio", "local_file"}
VALID_AUDIO_GUIDE_INTENTS = {"none", "lip_sync", "beat_sync"}
VALID_GROUP_MODES = {"continuous_oner", "scene_sequence"}

BLOCK_RE = re.compile(
    r"```json\s+frameforge-storyboard\s*\r?\n(.*?)\r?\n```",
    re.DOTALL,
)


def validate_storyboard(data: dict[str, Any]) -> list[str]:
    """Validate storyboard dict against FrameForge v1.0 contract. Returns list of errors."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Root must be a JSON object"]

    if data.get("version") != "1.0":
        errors.append("version must be '1.0'")

    work_id = data.get("work_id", "")
    if not isinstance(work_id, str) or not re.match(r"^[a-z0-9][a-z0-9-_]{1,63}$", work_id):
        errors.append(f"Invalid work_id: {work_id!r}")

    if not data.get("title"):
        errors.append("title is required")

    res = data.get("resolution")
    if not isinstance(res, dict):
        errors.append("resolution object is required")
    else:
        for k in ("width", "height", "fps"):
            if not isinstance(res.get(k), int) or res[k] <= 0:
                errors.append(f"resolution.{k} must be a positive integer")

    audio = data.get("audio")
    if not isinstance(audio, dict) or audio.get("mode") not in VALID_AUDIO_MODES:
        errors.append(f"audio.mode must be one of {sorted(VALID_AUDIO_MODES)}")

    cast_ids: set[str] = set()
    cast_var_map: dict[str, set[str]] = {}
    for c in data.get("cast", []):
        cid = c.get("id")
        if not cid or not c.get("name"):
            errors.append(f"cast item missing id/name: {c!r}")
        else:
            cast_ids.add(cid)
            cast_var_map[cid] = {v.get("id") for v in (c.get("variations") or []) if isinstance(v, dict) and v.get("id")}

    scene_ids: set[str] = set()
    for sc in data.get("scenes", []) or []:
        sc_id = sc.get("id")
        if not sc_id or not sc.get("name"):
            errors.append(f"scenes item missing id/name: {sc!r}")
        else:
            scene_ids.add(sc_id)

    prop_ids: set[str] = set()
    for pr in data.get("props", []) or []:
        pr_id = pr.get("id")
        if not pr_id or not pr.get("name"):
            errors.append(f"props item missing id/name: {pr!r}")
        else:
            prop_ids.add(pr_id)

    shots = data.get("shots")
    if not isinstance(shots, list) or not shots:
        errors.append("shots must be a non-empty list")
        return errors

    group_ids: set[str] = set()
    for g_idx, g in enumerate(data.get("shot_groups") or []):
        gid = g.get("id")
        if not isinstance(gid, str) or not gid.strip():
            errors.append(f"shot_groups[{g_idx}]: id is required")
            continue
        if gid in group_ids:
            errors.append(f"Duplicate shot_group id: {gid}")
        group_ids.add(gid)
        gmode = g.get("mode", "continuous_oner")
        if gmode not in VALID_GROUP_MODES:
            errors.append(f"shot_groups[{gid}]: invalid mode {gmode!r}")

    shot_ids: set[str] = set()
    for idx, s in enumerate(shots):
        sid = s.get("id", "")
        if not re.match(r"^shot_[0-9]{2,4}$", str(sid)):
            errors.append(f"shots[{idx}].id must match shot_XX, got {sid!r}")
        elif sid in shot_ids:
            errors.append(f"Duplicate shot id: {sid}")
        shot_ids.add(sid)

        dur = s.get("duration_sec")
        if not isinstance(dur, (int, float)) or dur < 1 or dur > 60:
            errors.append(f"{sid}: duration_sec must be between 1 and 60")

        vp = s.get("video_provider", "colab_h3")
        if vp not in VALID_VIDEO_PROVIDERS:
            errors.append(f"{sid}: invalid video_provider {vp!r}")

        hm = s.get("h3_mode", "ref2va")
        if hm not in VALID_H3_MODES:
            errors.append(f"{sid}: invalid h3_mode {hm!r}")

        ip = s.get("image_provider", "agent_image")
        if ip not in VALID_IMAGE_PROVIDERS:
            errors.append(f"{sid}: invalid image_provider {ip!r}")

        tr = s.get("transition_out", "cut")
        if tr not in VALID_TRANSITIONS:
            errors.append(f"{sid}: invalid transition_out {tr!r}")

        if not s.get("prompt") and vp in {"colab_h3", "colab_tela"}:
            errors.append(f"{sid}: prompt is required for {vp}")

        for ref in s.get("cast_refs", []):
            if ref not in cast_ids:
                errors.append(f"{sid}: unknown cast_ref {ref!r}")

        agm = s.get("audio_guide_mode", "none")
        if agm not in VALID_AUDIO_GUIDE_MODES:
            errors.append(f"{sid}: invalid audio_guide_mode {agm!r}")

        agi = s.get("audio_guide_intent", "none")
        if agi not in VALID_AUDIO_GUIDE_INTENTS:
            errors.append(f"{sid}: invalid audio_guide_intent {agi!r}")

        sc_ref = s.get("scene_ref")
        if sc_ref:
            if not isinstance(sc_ref, str):
                errors.append(f"{sid}: scene_ref must be a single scene id string (1 scene per shot)")
            elif scene_ids and sc_ref not in scene_ids:
                errors.append(f"{sid}: unknown scene_ref {sc_ref!r}")

        g_ref = s.get("group_id")
        if g_ref:
            if not isinstance(g_ref, str):
                errors.append(f"{sid}: group_id must be a string")
            elif group_ids and g_ref not in group_ids:
                errors.append(f"{sid}: unknown group_id {g_ref!r}")

        for pref in s.get("prop_refs", []) or []:
            if prop_ids and pref not in prop_ids:
                errors.append(f"{sid}: unknown prop_ref {pref!r}")

        c_vars = s.get("cast_variations") or {}
        if isinstance(c_vars, dict):
            for cid, vid in c_vars.items():
                if cid not in cast_ids:
                    errors.append(f"{sid}: cast_variations references unknown cast {cid!r}")
                elif vid and vid not in cast_var_map.get(cid, set()):
                    errors.append(f"{sid}: cast_variations[{cid!r}] references unknown variation {vid!r}")

    for seg in data.get("bgm_segments", []):
        bid = seg.get("id", "<unnamed>")
        prov = seg.get("provider", "local_catalog")
        if prov not in VALID_BGM_PROVIDERS:
            errors.append(f"bgm_segments[{bid}]: invalid provider {prov!r}")
        has_shots = bool(seg.get("shots"))
        has_range = seg.get("start_sec") is not None and seg.get("end_sec") is not None
        if not has_shots and not has_range:
            errors.append(f"bgm_segments[{bid}]: must specify non-empty shots or start_sec/end_sec")
        if has_range:
            if float(seg["end_sec"]) <= float(seg["start_sec"]):
                errors.append(f"bgm_segments[{bid}]: end_sec must be greater than start_sec")
        for sid in seg.get("shots", []) or []:
            if sid not in shot_ids:
                errors.append(f"bgm_segments[{bid}]: references unknown shot {sid!r}")
        if not seg.get("mood"):
            errors.append(f"bgm_segments[{bid}]: mood tags must be non-empty")

    return errors


def lint_storyboard(data: dict[str, Any]) -> list[str]:
    """Non-blocking directorial quality checks (speech rate, missing zh translations, etc.)."""
    warnings: list[str] = []
    if not isinstance(data, dict):
        return warnings
    shots_list = data.get("shots", []) or []
    for idx_s, s in enumerate(shots_list):
        sid = s.get("id", "shot")
        if idx_s > 0:
            prev_s = shots_list[idx_s - 1]
            same_scene = bool(s.get("scene_ref")) and s.get("scene_ref") == prev_s.get("scene_ref")
            cont_hint = (
                prev_s.get("transition_out") == "continue"
                or any(k in str(s.get("continuity") or "") for k in ("延续上一镜", "紧接上一镜", "无缝接续", "continuing from", "continues from"))
            )
            if same_scene and cont_hint and (s.get("keyframe_start_mode") or "ai_generate") == "ai_generate":
                warnings.append(
                    f"{sid}: 与上一镜 {prev_s.get('id', 'prev')} 处于同一场景（{s.get('scene_ref')}）且动作连续，建议将 keyframe_start_mode 改为 'prev_tail'（接上一镜尾帧）而非重新生成首帧，以避免画面跳切与服装/光影漂移"
                )
        dur = float(s.get("target_duration_sec") or s.get("duration_sec") or 0)
        dlg = (s.get("dialogue") or "").strip()
        if dlg and dur > 0:
            # Strip speaker labels like "老板：" and punctuation to count spoken units
            clean = re.sub(r"[A-Za-z0-9_\u4e00-\u9fff]+[:：]", "", dlg)
            cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", clean))
            en_words = len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", clean))
            if cjk_chars > 0:
                rate = cjk_chars / dur
                if rate > 5.5:
                    warnings.append(
                        f"{sid}: 中文台词语速偏快 ({cjk_chars}字 / {dur:.1f}s = {rate:.1f}字/秒 > 5.5字/秒上限，建议精简台词或拉长镜头)"
                    )
            elif en_words > 0:
                rate = en_words / dur
                if rate > 3.5:
                    warnings.append(
                        f"{sid}: 英文台词语速偏快 ({en_words} words / {dur:.1f}s = {rate:.1f} w/s > 3.5 w/s)"
                    )
        # H3-Context-IR structure completeness lint (supports Paradigm A full IR & Paradigm B compact action IR)
        vp = s.get("video_provider", "colab_h3")
        if vp == "colab_h3":
            pr = (s.get("prompt") or "").strip()
            is_action_paradigm = ("Subject:" in pr and "Action:" in pr)
            has_body = ("integrated_multimodal_description:" in pr) or ("detailed_description:" in pr)
            has_sound = "overall_soundscape:" in pr
            has_music = "non_diegetic_music:" in pr
            if not is_action_paradigm:
                missing_sec = []
                if not has_body:
                    missing_sec.append("integrated_multimodal_description / detailed_description")
                if not has_sound:
                    missing_sec.append("overall_soundscape")
                if not has_music:
                    missing_sec.append("non_diegetic_music")
                if missing_sec:
                    warnings.append(
                        f"{sid}: 提示词未包含标准 H3-Context-IR 结构字段 ({', '.join(missing_sec)})，建议按 references/h3-ir-base-en.txt 或 h3-ir-ref-en.txt 补全以获得官方 768p 级音画效果"
                    )
                elif len(pr) < 220:
                    warnings.append(
                        f"{sid}: H3-Context-IR 提示词偏短 ({len(pr)} chars < 220)，建议看图补齐前景/背景、光影材质与秒级动作节拍"
                    )
            # 1-2s variable sub-beat density check for >=6s H3 shots (prevents monotonous 8s single-loop motion)
            if dur >= 6.0:
                tb = s.get("timeline_beats") if isinstance(s.get("timeline_beats"), list) else []
                ts_matches = re.findall(
                    r"(?:From\s+\d+(?:\.\d+)?\s+to\s+\d+(?:\.\d+)?\s*(?:s|sec|seconds?)|\b\d+(?:\.\d+)?\s*[-–~]\s*\d+(?:\.\d+)?\s*(?:s|sec|秒)|\b\d{2}:\d{2}\s*[-–~]\s*\d{2}:\d{2})",
                    pr,
                    flags=re.IGNORECASE,
                )
                beat_cnt = max(len(tb), len(ts_matches))
                min_beats = 4 if dur >= 8.0 else 3
                if beat_cnt < min_beats:
                    warnings.append(
                        f"{sid}: {dur:.0f}s 镜头仅检测到 {beat_cnt} 个显式秒级节拍（建议 >= {min_beats} 拍），请按 1–2s 可变节奏（1s 爆发/转折 + 2s 合并连招，如 From 0.00 to 1.00 seconds ...）细化动作防止画面单调"
                    )
    return warnings


def render_video_md(data: dict[str, Any]) -> str:
    """Render a human-readable, rea-video-compatible VIDEO.md with embedded canonical JSON."""
    res = data["resolution"]
    audio = data["audio"]
    total_sec = sum(float(s["duration_sec"]) for s in data["shots"])

    lines: list[str] = [
        f"# VIDEO.md — {data['title']}",
        "",
        f"- **Work ID**: `{data['work_id']}`",
        f"- **配方模板**: `{data.get('recipe') or 'custom'}`",
        f"- **总时长（预估）**: `{total_sec:.1f}s`（共 `{len(data['shots'])}` 个分镜）",
        f"- **规格**: `{res['width']}x{res['height']} @ {res['fps']}fps`",
        f"- **音频模式**: `{audio['mode']}` | **字幕**: `{audio.get('subtitle_mode') or ('bilingual' if audio.get('subtitles', True) else 'none')}`",
    ]
    if data.get("style"):
        lines.append(f"- **整体画风**: {data['style']}")
    if data.get("logline"):
        lines.append(f"- **故事梗概**: {data['logline']}")

    if data.get("remake"):
        rm = data["remake"]
        lines += [
            "",
            "## 参考片重制配置（Remake）",
            "",
            f"- **模式**: `{rm.get('mode', 'rea_high_fidelity')}` | **参考原片**: `{rm.get('source_video', '')}` | **rea 目录**: `{rm.get('rea_dir', '')}`",
        ]

    if data.get("rhythm"):
        rh = data["rhythm"]
        lines += [
            "",
            "## 节奏曲线（Rhythm）",
            "",
            f"- **节奏定位**: {rh.get('pacing', '')}",
            f"- **镜头长短分布**: {rh.get('shot_length_curve', '')}",
        ]
        if rh.get("notes"):
            lines.append(f"- **备注**: {rh['notes']}")

    if data.get("moments"):
        lines += [
            "",
            "## 高光时刻表（Moments）",
            "",
            "| 镜头 | 时间点 | 标签 | 说明 |",
            "| :--- | :---: | :--- | :--- |",
        ]
        for m in data["moments"]:
            lines.append(
                f"| `{m.get('shot_id', '')}` | `{m.get('time_hint', '')}` "
                f"| **{m.get('label', '')}** | {m.get('description', '')} |"
            )

    if data.get("cast"):
        lines += [
            "",
            "## 角色定妆（Cast / Character Bible）",
            "",
            "| ID | 角色 | 图片来源 | 路径 | 设定 |",
            "| :--- | :--- | :---: | :--- | :--- |",
        ]
        for c in data["cast"]:
            lines.append(
                f"| `{c['id']}` | {c['name']} | `{c.get('image_provider', 'agent_image')}` "
                f"| `{c.get('image_path', '')}` | {c.get('description', '')} |"
            )

    if data.get("bgm_segments"):
        lines += [
            "",
            "## 分段 BGM 规划（Segmented BGM）",
            "",
            "| ID | 覆盖分镜 | 来源 | 情绪标签 | 风格描述 | 音量 / 闪避 |",
            "| :--- | :--- | :---: | :--- | :--- | :---: |",
        ]
        for b in data["bgm_segments"]:
            shots_str = ", ".join(b["shots"])
            mood_str = ", ".join(b["mood"])
            vol = b.get("volume", 0.18)
            duck = "开" if b.get("ducking", True) else "关"
            lines.append(
                f"| `{b['id']}` | `{shots_str}` | `{b.get('provider', 'local_catalog')}` "
                f"| {mood_str} | {b.get('description', '')} | `{vol}` / {duck} |"
            )

    lines += [
        "",
        "## 分镜时间轴（Shot Breakdown）",
        "",
        "| 分镜 | 时段 | 时长 | 视频引擎 | 模式 | 转场 | 台词 / 字幕 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    cursor = 0.0
    for s in data["shots"]:
        dur = float(s["duration_sec"])
        span = f"{cursor:.1f}s–{cursor + dur:.1f}s"
        cursor += dur
        text = s.get("dialogue") or s.get("subtitle") or "（无对白）"
        lines.append(
            f"| `{s['id']}` | `{span}` | `{dur:.1f}s` | `{s.get('video_provider', 'colab_h3')}` "
            f"| `{s.get('h3_mode', 'ref2va')}` | `{s.get('transition_out', 'cut')}` | {text} |"
        )

    lines += ["", "## 分镜详情（Shot Specs）", ""]
    for s in data["shots"]:
        rep_tag = " ⭐代表性先验镜" if s.get("representative") else ""
        lines.append(f"### {s['id']} — {s.get('title', '')}{rep_tag}")
        lines.append(
            f"- **参数**: `{s['duration_sec']}s` | 引擎 `{s.get('video_provider', 'colab_h3')}` "
            f"(`{s.get('h3_mode', 'ref2va')}`) | 转场 `{s.get('transition_out', 'cut')}`"
        )
        if s.get("drive_video"):
            lines.append(f"- **动作驱动视频**: `{s['drive_video']}`（目标卡点时长 `{s.get('target_duration_sec', s['duration_sec'])}s`）")
        if s.get("keyframe_start"):
            lines.append(f"- **关键帧首图**: `{s['keyframe_start']}`")
        if s.get("cast_refs"):
            lines.append(f"- **角色引用**: `{', '.join(s['cast_refs'])}`")
        if s.get("camera"):
            lines.append(f"- **运镜与景别**: {s['camera']}")
        if s.get("lighting"):
            lines.append(f"- **光影色温**: {s['lighting']}")
        if s.get("action_beats"):
            ab = s["action_beats"]
            lines.append(f"- **动作三拍**: 起手 `{ab.get('start', '')}` → 峰值 `{ab.get('peak', '')}` → 落点 `{ab.get('end', '')}`")
        if s.get("sound_cues"):
            lines.append(f"- **声画卡点**: {s['sound_cues']}")
        if s.get("continuity"):
            lines.append(f"- **连戏约束**: {s['continuity']}")
        if s.get("dialogue"):
            lines.append(f"- **台词**: {s['dialogue']}")
        if s.get("edit_prompt"):
            lines.append(f"- **AI 精剪指令 (`edit_prompt`)**: {s['edit_prompt']}")
        lines.append(f"- **提示词**: {s.get('prompt', '')}")
        lines.append("")

    lines += [
        "---",
        "",
        "## 机器可读蓝图（Canonical Storyboard JSON）",
        "",
        "```json frameforge-storyboard",
        json.dumps(data, ensure_ascii=False, indent=2),
        "```",
        "",
    ]
    return "\n".join(lines)


def parse_video_md(md_text: str) -> dict[str, Any]:
    """Extract and parse the embedded storyboard JSON block from VIDEO.md."""
    m = BLOCK_RE.search(md_text)
    if not m:
        raise ValueError("No ```json frameforge-storyboard block found in VIDEO.md")
    return json.loads(m.group(1))


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge VIDEO.md <-> storyboard.json tool")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_render = sub.add_parser("render", help="Render VIDEO.md from storyboard.json")
    p_render.add_argument("--storyboard", required=True)
    p_render.add_argument("--out", required=True)

    p_compile = sub.add_parser("compile", help="Compile VIDEO.md into validated storyboard.json")
    p_compile.add_argument("--video-md", required=True)
    p_compile.add_argument("--out", required=True)

    p_val = sub.add_parser("validate", help="Validate storyboard.json")
    p_val.add_argument("--storyboard", required=True)

    args = ap.parse_args()

    if args.cmd == "render":
        data = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
        errs = validate_storyboard(data)
        if errs:
            print("Validation failed:\n- " + "\n- ".join(errs), file=sys.stderr)
            return 1
        Path(args.out).write_text(render_video_md(data), encoding="utf-8")
        print(f"[OK] Rendered {args.out}")
        return 0

    if args.cmd == "compile":
        data = parse_video_md(Path(args.video_md).read_text(encoding="utf-8"))
        errs = validate_storyboard(data)
        if errs:
            print("Validation failed:\n- " + "\n- ".join(errs), file=sys.stderr)
            return 1
        Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[OK] Compiled {args.out}")
        return 0

    if args.cmd == "validate":
        data = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
        errs = validate_storyboard(data)
        if errs:
            print("Validation failed:\n- " + "\n- ".join(errs), file=sys.stderr)
            return 1
        warns = lint_storyboard(data)
        for w in warns:
            print(f"[WARN] {w}", file=sys.stderr)
        print(f"[OK] Valid storyboard: {data['work_id']} ({len(data['shots'])} shots, {len(warns)} warnings)")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
