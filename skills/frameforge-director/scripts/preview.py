# -*- coding: utf-8 -*-
"""Generate a unified 4-tab visual studio dashboard (output/studio.html) for a FrameForge work.

Tabs:
  1. 设计拍板 (Design Brief)
  2. 定妆与关键帧 (Cast & Keyframes — Step 2A / 2B)
  3. 制作进度 (Production Progress — live state.json + playable completed clips)
  4. 成片与账单 (Final Cut & Full Cost Report)

Usage:
  python pipeline/preview.py --work works/my_drama [--tab progress]
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

STUDIO_CSS = """
*, *::before, *::after { box-sizing:border-box; }
:root { --bg:#0f1115; --card:#161a22; --border:#252c3a; --text:#e6e8ee; --muted:#9aa3b2; --accent:#4d6bfe; }
body { margin:0; padding:24px; background:var(--bg); color:var(--text); font-family:system-ui,-apple-system,sans-serif; }
.wrap { max-width:1180px; margin:0 auto; }
h1 { margin:0 0 6px; font-size:24px; }
h2 { margin:20px 0 12px; font-size:17px; color:#dce3f0; border-left:3px solid var(--accent); padding-left:10px; }
.sub { color:var(--muted); margin-bottom:16px; font-size:13.5px; }
.tabs { display:flex; gap:8px; border-bottom:1px solid var(--border); margin-bottom:20px; flex-wrap:wrap; }
.tab-btn { background:transparent; color:var(--muted); border:none; border-bottom:2px solid transparent; padding:10px 16px; font-size:14px; font-weight:600; cursor:pointer; }
.tab-btn:hover { color:var(--text); }
.tab-btn.active { color:#fff; border-bottom-color:var(--accent); }
.tab-panel { display:none; }
.tab-panel.active { display:block; }
.stats-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; margin-bottom:20px; }
.stat { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:12px 14px; }
.stat-k { font-size:12px; color:#8b95a7; margin-bottom:4px; }
.stat-v { font-size:18px; font-weight:600; color:#f1f5f9; }
.stat-sub { font-size:11px; color:#6ee7b7; margin-top:2px; }
.progress-bar-wrap { background:#1c222e; border-radius:999px; height:12px; overflow:hidden; margin:10px 0 16px; }
.progress-bar-fill { background:linear-gradient(90deg,#4d6bfe,#38bdf8); height:100%; transition:width .3s; }
.hero-video { width:100%; max-height:540px; background:#000; border-radius:12px; margin-bottom:20px; }
.cast-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(230px,1fr)); gap:14px; margin-bottom:16px; }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(510px,1fr)); gap:16px; }
.card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px; }
.card-head { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-bottom:10px; }
.pill { font-size:12px; padding:2px 8px; border-radius:999px; background:#232a38; color:#cbd3e1; }
.status-done { background:#143826; color:#6ee7b7; }
.status-running { background:#1e3a5f; color:#7dd3fc; }
.status-failed { background:#3f181c; color:#fca5a5; }
.status-pending { background:#232a38; color:#9aa3b2; }
.media-row { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:10px; }
.media-single { margin-bottom:10px; }
.thumb, .shot-video { width:100%; height:340px; object-fit:contain; background:#0b0d11; border-radius:8px; display:block; }
.cast-img { width:100%; height:240px; object-fit:contain; background:#0b0d11; border-radius:8px; margin-bottom:8px; display:block; }
.empty { display:flex; align-items:center; justify-content:center; text-align:center; padding:12px; color:#7c8599; font-size:13px; border:1px dashed #2e3646; min-height:140px; border-radius:8px; }
.meta { font-size:13px; color:#c5ccda; line-height:1.65; }
.toolbar { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:12px; flex-wrap:wrap; }
.btn { background:#232a38; color:#e6e8ee; border:1px solid #334155; border-radius:8px; padding:6px 12px; font-size:12.5px; cursor:pointer; }
.btn:hover { background:#2d3748; }
table { width:100%; border-collapse:collapse; background:var(--card); border-radius:10px; overflow:hidden; margin-bottom:16px; font-size:13px; }
th, td { padding:10px 12px; border-bottom:1px solid var(--border); text-align:left; }
th { background:#1c222e; color:#cbd5e1; }
pre { white-space:pre-wrap; background:#0c0f14; padding:10px; border-radius:8px; font-size:12px; max-height:160px; overflow:auto; }
"""


def rel_from_output(work_dir: Path, target: Path) -> str:
    if not target.is_file():
        return ""
    try:
        return "../" + target.relative_to(work_dir).as_posix()
    except ValueError:
        return target.as_posix()


def load_json_if_exists(path: Path, default: Any = None) -> Any:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def _render_cast_html(work_dir: Path, sb: dict[str, Any]) -> str:
    cast = sb.get("cast", [])
    if not cast:
        return ""
    items: list[str] = []
    for c in cast:
        img_html = "<div class='cast-img empty'>待生成定妆照（Step 2A）</div>"
        if c.get("image_path"):
            src = rel_from_output(work_dir, work_dir / c["image_path"])
            if src:
                img_html = f"<img class='cast-img' src='{html.escape(src)}' alt='{html.escape(c['name'])}' />"
        voice_html = ""
        vp = c.get("voice_provider", "bootstrap_first")
        if c.get("voice_path"):
            vsrc = rel_from_output(work_dir, work_dir / c["voice_path"])
            if vsrc:
                voice_html = f"<audio controls style='width:100%;height:32px;margin-top:6px' src='{html.escape(vsrc)}'></audio>"
        if not voice_html:
            voice_html = f"<div class='meta' style='margin-top:4px;font-size:12px;color:#8b95a7'>定音策略：<code>{html.escape(vp)}</code></div>"
        items.append(
            f"<div class='card'>{img_html}"
            f"<div><strong>{html.escape(c['name'])}</strong> "
            f"<span class='pill'>{html.escape(c['id'])}</span> "
            f"<span class='pill'>{html.escape(c.get('image_provider', 'agent_image'))}</span></div>"
            f"<div class='meta'>{html.escape(c.get('description', ''))}</div>{voice_html}</div>"
        )
    return f"<h2>Step 2A｜角色定妆与定音（Character & Voice Bible）</h2><div class='cast-grid'>{''.join(items)}</div>"


def _render_bgm_table(sb: dict[str, Any]) -> str:
    segs = sb.get("bgm_segments", [])
    if not segs:
        return "<h2>分段 BGM 规划</h2><div class='card meta'>当前未启用额外 BGM（纯原生配音 + 环境音效）</div>"
    rows: list[str] = []
    for seg in segs:
        rows.append(
            "<tr>"
            f"<td><code>{html.escape(seg['id'])}</code></td>"
            f"<td><code>{html.escape(', '.join(seg.get('shots', [])))}</code></td>"
            f"<td><code>{html.escape(seg.get('provider', 'local_catalog'))}</code></td>"
            f"<td>{html.escape(', '.join(seg.get('mood', [])))}</td>"
            f"<td>{html.escape(seg.get('description', ''))}</td>"
            f"<td>音量 {seg.get('volume', 0.18)} / 闪避 {'开' if seg.get('ducking', True) else '关'}</td>"
            "</tr>"
        )
    return (
        "<h2>分段 BGM 规划（Segmented BGM）</h2>"
        "<table><thead><tr><th>段 ID</th><th>覆盖分镜</th><th>来源</th><th>情绪标签</th><th>风格描述</th><th>混音设置</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_cost_cards(work_dir: Path, sb: dict[str, Any], state: dict[str, Any], cu: dict[str, Any] | None) -> str:
    shots = sb.get("shots", [])
    done_shots = sum(1 for s in state.get("shots", {}).values() if s.get("status") == "done")
    total_render_sec = sum(float(s.get("elapsed_sec", 0.0)) for s in state.get("shots", {}).values())
    final_mp4 = work_dir / "output" / "final.mp4"
    size_mb = f"{final_mp4.stat().st_size / 2**20:.2f} MB" if final_mp4.is_file() else "未合成"
    post_rep = load_json_if_exists(work_dir / "output" / "postprocess_report.json", {}) or {}
    final_dur = f"{post_rep.get('total_duration_sec', sum(s['duration_sec'] for s in shots))}s"

    cards: list[str] = []
    if cu:
        cards.append(
            f"<div class='stat'><div class='stat-k'>本次 CU 消耗</div>"
            f"<div class='stat-v'>{html.escape(str(cu.get('consumed_cu', '?')))} CU</div>"
            f"<div class='stat-sub'>{html.escape(str(cu.get('start_cu', '?')))} → {html.escape(str(cu.get('end_cu', '?')))} CU</div></div>"
        )
        cards.append(
            f"<div class='stat'><div class='stat-k'>云端算力状态</div>"
            f"<div class='stat-v'>已释放（{cu.get('active_runtimes_after_release', 0)} 台活跃）</div>"
            f"<div class='stat-sub'>{html.escape(str(cu.get('accelerator', 'L4')))} · 当前 0 CU/h</div></div>"
        )
    cards.append(
        f"<div class='stat'><div class='stat-k'>分镜完成与渲染耗时</div>"
        f"<div class='stat-v'>{done_shots} / {len(shots)} 镜</div>"
        f"<div class='stat-sub'>云端推理合计 {total_render_sec:.1f}s</div></div>"
    )
    cards.append(
        f"<div class='stat'><div class='stat-k'>最终成片规格</div>"
        f"<div class='stat-v'>{html.escape(final_dur)}</div>"
        f"<div class='stat-sub'>{html.escape(size_mb)} · {sb['resolution']['width']}x{sb['resolution']['height']}</div></div>"
    )
    return f"<h2>完整消耗与产出统计</h2><div class='stats-grid'>{''.join(cards)}</div>"


def build_studio_html(work_dir: Path, default_tab: str = "auto") -> Path:
    """Build unified 4-tab studio.html (Design / Cast & Keyframes / Progress / Final Cut)."""
    sb = json.loads((work_dir / "storyboard.json").read_text(encoding="utf-8"))
    state = load_json_if_exists(work_dir / "state.json", {"shots": {}})
    cu = load_json_if_exists(work_dir / "cu_report.json", None)
    out_dir = work_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    shots = sb["shots"]
    total_sec = sum(float(s["duration_sec"]) for s in shots)
    done_cnt = sum(1 for s in shots if state.get("shots", {}).get(s["id"], {}).get("status") == "done")
    running_cnt = sum(1 for s in shots if state.get("shots", {}).get(s["id"], {}).get("status") == "running")
    pct = int(round((done_cnt / len(shots)) * 100)) if shots else 0
    has_final = (out_dir / "final.mp4").is_file()

    if default_tab == "auto":
        if has_final:
            active_tab = "final"
        elif done_cnt > 0 or running_cnt > 0:
            active_tab = "progress"
        elif any((work_dir / s.get("keyframe_start", "")).is_file() for s in shots if s.get("keyframe_start")):
            active_tab = "storyboard"
        else:
            active_tab = "design"
    else:
        active_tab = default_tab

    bgm_by_shot: dict[str, str] = {}
    for seg in sb.get("bgm_segments", []):
        label = f"{seg['id']} ({', '.join(seg.get('mood', []))})"
        for sid in seg.get("shots", []):
            bgm_by_shot[sid] = label

    # Tab 1: Design Brief
    outline_rows = []
    for s in shots:
        outline_rows.append(
            "<tr>"
            f"<td><code>{html.escape(s['id'])}</code></td>"
            f"<td>{html.escape(s.get('title', ''))}</td>"
            f"<td>{s['duration_sec']}s</td>"
            f"<td><code>{html.escape(s.get('video_provider', 'colab_h3'))}</code> / <code>{html.escape(s.get('h3_mode', 'ref2va'))}</code></td>"
            f"<td><code>{html.escape(s.get('transition_out', 'cut'))}</code></td>"
            f"<td>{html.escape(s.get('dialogue') or s.get('subtitle') or '（无对白）')}</td>"
            "</tr>"
        )
    tab1_html = (
        "<div class='card' style='margin-bottom:16px'><div class='meta'>"
        f"<div><b>故事梗概：</b>{html.escape(sb.get('logline', '（未填写）'))}</div>"
        f"<div><b>整体画风：</b>{html.escape(sb.get('style', '（未填写）'))}</div>"
        f"<div><b>音频与字幕：</b>mode=<code>{html.escape(sb['audio']['mode'])}</code> ｜ 字幕=<code>{sb['audio'].get('subtitles', True)}</code></div>"
        "</div></div>"
        + _render_bgm_table(sb)
        + "<h2>分镜大纲总览</h2>"
        + "<table><thead><tr><th>分镜</th><th>标题</th><th>时长</th><th>引擎/模式</th><th>转场</th><th>台词/字幕</th></tr></thead>"
        + f"<tbody>{''.join(outline_rows)}</tbody></table>"
    )

    # Tab 2: Cast & Keyframes (Step 2A + 2B)
    kf_cards: list[str] = []
    for shot in shots:
        sid = shot["id"]
        h3_mode = shot.get("h3_mode", "ref2va")
        shot_dir = work_dir / "shots" / sid
        kf_path = work_dir / shot["keyframe_start"] if shot.get("keyframe_start") else (shot_dir / "keyframe_start.jpg")
        kf_src = rel_from_output(work_dir, kf_path)
        if kf_src:
            kf_html = f"<img class='thumb' src='{html.escape(kf_src)}' alt='{html.escape(sid)}' />"
        elif h3_mode == "motion_extend":
            kf_html = "<div class='thumb empty'>连续接力镜头（motion_extend）<br/>渲染时自动截取上一镜真实尾帧，无需预画首帧</div>"
        else:
            kf_html = "<div class='thumb empty'>待生成关键帧（Step 2B）</div>"

        kf_cards.append(f"""
        <div class="card">
          <div class="card-head">
            <strong>{html.escape(sid)}</strong>
            <span>{html.escape(shot.get('title', ''))}</span>
            <span class="pill">{html.escape(str(shot['duration_sec']))}s</span>
            <span class="pill">{html.escape(h3_mode)}</span>
            <span class="pill">{html.escape(shot.get('transition_out', 'cut'))}</span>
          </div>
          <div class="media-single">{kf_html}</div>
          <div class="meta">
            <div><b>台词/字幕：</b>{html.escape(shot.get('dialogue') or shot.get('subtitle') or '（无）')}</div>
            <div><b>BGM 段：</b>{html.escape(bgm_by_shot.get(sid, '（无）'))}</div>
            {f"<div><b>AI 精剪指令：</b>{html.escape(shot['edit_prompt'])}</div>" if shot.get('edit_prompt') else ""}
            <details><summary>提示词</summary><pre>{html.escape(shot.get('prompt', ''))}</pre></details>
          </div>
        </div>
        """)
    tab2_html = _render_cast_html(work_dir, sb) + f"<h2>Step 2B｜逐镜关键帧审图</h2><div class='grid'>{''.join(kf_cards)}</div>"

    # Tab 3: Production Progress (Phase -1 BGM + Phase 0 Voice Bootstrap + Phase 1 Shot Rendering)
    bgm_prog_cards: list[str] = []
    for seg in sb.get("bgm_segments", []):
        bid = seg["id"]
        bst = state.get("bgm", {}).get(bid, {})
        bprov = seg.get("provider", "local_catalog")
        bpath = work_dir / "bgm" / f"{bid}.wav"
        if not bpath.is_file():
            for ext in (".mp3", ".m4a", ".flac", ".ogg"):
                alt = work_dir / "bgm" / f"{bid}{ext}"
                if alt.is_file():
                    bpath = alt
                    break
        if not bpath.is_file() and seg.get("source"):
            cand = Path(seg["source"])
            bpath = cand if cand.is_absolute() else (work_dir / cand)
        bsrc = rel_from_output(work_dir, bpath)
        bstatus = bst.get("status") or ("done" if bsrc else "pending")
        belapsed = bst.get("elapsed_sec")
        baudio_html = (
            f"<audio controls style='width:100%;height:34px;margin-top:8px' src='{html.escape(bsrc)}'></audio>"
            if bsrc
            else f"<div class='meta' style='margin-top:8px;color:#7c8599'>状态：{html.escape(bstatus)}（Phase -1 生成后自动拉回试听）</div>"
        )
        bgm_prog_cards.append(f"""
        <div class="card">
          <div class="card-head">
            <strong>{html.escape(bid)}</strong>
            <span class="pill">{html.escape(bprov)}</span>
            <span class="pill status-{html.escape('done' if bstatus in ('done', 'reused') else bstatus)}">{html.escape(bstatus)}</span>
            {f"<span class='pill'>{belapsed}s</span>" if belapsed is not None else ""}
          </div>
          <div class="meta" style="font-size:12px">覆盖分镜：<code>{html.escape(', '.join(seg.get('shots', [])))}</code> ｜ 风格：{html.escape(', '.join(seg.get('mood', [])))} {html.escape(seg.get('description', ''))}</div>
          {baudio_html}
        </div>
        """)
    phase_bgm_html = (
        f"<h2>Phase -1｜分段 / 全局 BGM 进度与实时试听</h2><div class='cast-grid'>{''.join(bgm_prog_cards)}</div>"
        if bgm_prog_cards
        else ""
    )

    voice_prog_cards: list[str] = []
    for c in sb.get("cast", []):
        cid = c["id"]
        vst = state.get("voices", {}).get(cid, {})
        vpath = work_dir / (c.get("voice_path") or f"cast/{cid}_voice.wav")
        vsrc = rel_from_output(work_dir, vpath)
        vstatus = vst.get("status") or ("done" if vsrc else "pending")
        velapsed = vst.get("elapsed_sec")
        audio_html = (
            f"<audio controls style='width:100%;height:34px;margin-top:8px' src='{html.escape(vsrc)}'></audio>"
            if vsrc
            else f"<div class='meta' style='margin-top:8px;color:#7c8599'>状态：{html.escape(vstatus)}（Phase 0 静音棚定音生成后自动拉回试听）</div>"
        )
        voice_prog_cards.append(f"""
        <div class="card">
          <div class="card-head">
            <strong>{html.escape(c['name'])}</strong>
            <span class="pill">{html.escape(cid)}</span>
            <span class="pill status-{html.escape('done' if vstatus in ('done', 'reused') else vstatus)}">{html.escape(vstatus)}</span>
            {f"<span class='pill'>{velapsed}s</span>" if velapsed is not None else ""}
          </div>
          {audio_html}
        </div>
        """)
    phase0_html = (
        f"<h2>Phase 0｜角色定音进度与实时试听</h2><div class='cast-grid'>{''.join(voice_prog_cards)}</div>"
        if voice_prog_cards
        else ""
    )

    prog_cards: list[str] = []
    for shot in shots:
        sid = shot["id"]
        st = state.get("shots", {}).get(sid, {})
        status = st.get("status", "pending")
        elapsed = st.get("elapsed_sec")
        seed = st.get("seed")
        ref_auds = st.get("ref_audios") or []
        shot_dir = work_dir / "shots" / sid
        vid_path = shot_dir / "final.mp4" if (shot_dir / "final.mp4").is_file() else (shot_dir / "raw.mp4")
        vid_src = rel_from_output(work_dir, vid_path)
        vid_html = (
            f"<video class='shot-video' controls src='{html.escape(vid_src)}'></video>"
            if vid_src
            else f"<div class='shot-video empty'>状态：{html.escape(status)}（尚未生成视频）</div>"
        )
        prog_cards.append(f"""
        <div class="card" data-shot="{html.escape(sid)}">
          <div class="card-head">
            <strong>{html.escape(sid)}</strong>
            <span>{html.escape(shot.get('title', ''))}</span>
            <span class="pill status-{html.escape(status)}">{html.escape(status)}</span>
            {f"<span class='pill'>{elapsed}s</span>" if elapsed is not None else ""}
            {f"<span class='pill'>seed {seed}</span>" if seed is not None else ""}
            {f"<span class='pill'>声纹: {html.escape(', '.join(ref_auds))}</span>" if ref_auds else ""}
          </div>
          <div class="media-single">{vid_html}</div>
          <div class="meta"><b>台词：</b>{html.escape(shot.get('dialogue') or '（无）')}</div>
        </div>
        """)
    tab3_html = f"""
    <div class="toolbar">
      <div><strong>当前制作进度：</strong>{done_cnt} / {len(shots)} 镜已完成（{pct}%）{f" ｜ 阶段：<code>{html.escape(state.get('phase', ''))}</code>" if state.get('phase') else ""}</div>
      <div>
        <button class="btn" onclick="location.reload()">刷新最新进度</button>
        <button class="btn" id="autoRefreshBtn" onclick="toggleAutoRefresh()">开启 10s 自动刷新</button>
      </div>
    </div>
    <div class="progress-bar-wrap"><div class="progress-bar-fill" style="width:{pct}%"></div></div>
    {phase_bgm_html}
    {phase0_html}
    <h2>Phase 1｜分镜渲染进度与片段预览</h2>
    <div class="grid">{''.join(prog_cards)}</div>
    """

    # Tab 4: Final Cut & Full Cost Report
    final_cards: list[str] = []
    for shot in shots:
        sid = shot["id"]
        st = state.get("shots", {}).get(sid, {})
        shot_dir = work_dir / "shots" / sid
        kf_path = work_dir / shot["keyframe_start"] if shot.get("keyframe_start") else (shot_dir / "prev_tail.jpg")
        kf_src = rel_from_output(work_dir, kf_path)
        vid_path = shot_dir / "final.mp4" if (shot_dir / "final.mp4").is_file() else (shot_dir / "raw.mp4")
        vid_src = rel_from_output(work_dir, vid_path)
        kf_html = f"<img class='thumb' src='{html.escape(kf_src)}' alt='{html.escape(sid)}' />" if kf_src else "<div class='thumb empty'>无首帧</div>"
        vid_html = f"<video class='shot-video' controls src='{html.escape(vid_src)}'></video>" if vid_src else "<div class='shot-video empty'>待生成</div>"
        final_cards.append(f"""
        <div class="card">
          <div class="card-head">
            <strong>{html.escape(sid)}</strong>
            <span>{html.escape(shot.get('title', ''))}</span>
            <span class="pill">{html.escape(str(shot['duration_sec']))}s</span>
            <span class="pill status-{html.escape(st.get('status', 'pending'))}">{html.escape(st.get('status', 'pending'))}</span>
          </div>
          <div class="media-row">{kf_html}{vid_html}</div>
          <div class="meta"><b>台词：</b>{html.escape(shot.get('dialogue') or '（无）')}</div>
        </div>
        """)
    hero_html = (
        "<h2>最终成片预览</h2><video class='hero-video' controls src='final.mp4'></video>"
        if has_final
        else "<div class='empty' style='margin-bottom:16px'>成片尚未合成（全部镜次完成后运行 postprocess.py）</div>"
    )
    has_compare = (work_dir / "output" / "compare.mp4").is_file()
    compare_html = (
        "<h2>原片 vs 重制片并排对比（Side-by-Side Compare）</h2>"
        "<video class='hero-video' controls src='compare.mp4'></video>"
        if has_compare
        else ""
    )
    tab4_html = _render_cost_cards(work_dir, sb, state, cu) + hero_html + compare_html + f"<h2>逐镜首帧 / 成片对照</h2><div class='grid'>{''.join(final_cards)}</div>"

    tabs = [
        ("design", "1. 设计拍板"),
        ("storyboard", "2. 定妆与关键帧"),
        ("progress", f"3. 制作进度 ({done_cnt}/{len(shots)})"),
        ("final", "4. 成片与账单"),
    ]
    tab_btns = "".join(
        f"<button class='tab-btn {'active' if tid == active_tab else ''}' data-tab='{tid}' onclick=\"switchTab('{tid}')\">{label}</button>"
        for tid, label in tabs
    )

    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>FrameForge 制片台 — {html.escape(sb['title'])}</title>
  <style>{STUDIO_CSS}</style>
</head>
<body>
  <div class="wrap">
    <h1>FrameForge 制片台 — {html.escape(sb['title'])}</h1>
    <div class="sub">Work ID: <code>{html.escape(sb['work_id'])}</code> ｜ 总时长: <code>{total_sec:.1f}s</code>（{len(shots)} 镜）｜ 规格: <code>{sb['resolution']['width']}x{sb['resolution']['height']}@{sb['resolution']['fps']}fps</code> ｜ 音频: <code>{html.escape(sb['audio']['mode'])}</code></div>
    <div class="tabs">{tab_btns}</div>
    <section id="tab-design" class="tab-panel {'active' if active_tab == 'design' else ''}">{tab1_html}</section>
    <section id="tab-storyboard" class="tab-panel {'active' if active_tab == 'storyboard' else ''}">{tab2_html}</section>
    <section id="tab-progress" class="tab-panel {'active' if active_tab == 'progress' else ''}">{tab3_html}</section>
    <section id="tab-final" class="tab-panel {'active' if active_tab == 'final' else ''}">{tab4_html}</section>
  </div>
  <script>
    function switchTab(id) {{
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === id));
      document.querySelectorAll('.tab-panel').forEach(p => p.classList.toggle('active', p.id === 'tab-' + id));
      try {{ localStorage.setItem('ff_tab_{html.escape(sb['work_id'])}', id); }} catch (e) {{}}
    }}
    let timer = null;
    function toggleAutoRefresh() {{
      const btn = document.getElementById('autoRefreshBtn');
      if (timer) {{ clearInterval(timer); timer = null; btn.textContent = '开启 10s 自动刷新'; }}
      else {{ timer = setInterval(() => location.reload(), 10000); btn.textContent = '关闭自动刷新 (运行中)'; }}
    }}
    (function() {{
      try {{
        const saved = localStorage.getItem('ff_tab_{html.escape(sb['work_id'])}');
        if (saved && document.getElementById('tab-' + saved)) switchTab(saved);
      }} catch (e) {{}}
    }})();
  </script>
</body>
</html>
"""
    studio_path = out_dir / "studio.html"
    studio_path.write_text(page, encoding="utf-8")
    print(f"[OK] Studio HTML generated: {studio_path} (default_tab={active_tab})")
    return studio_path


# Backward-compatible alias for existing callers/tests
def build_preview_html(work_dir: Path, stage: str = "auto") -> Path:
    return build_studio_html(work_dir, default_tab=stage)


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge unified 4-tab studio HTML generator")
    ap.add_argument("--work", required=True)
    ap.add_argument("--tab", "--stage", dest="tab", choices=["auto", "design", "storyboard", "progress", "final"], default="auto")
    args = ap.parse_args()
    build_studio_html(Path(args.work), default_tab=args.tab)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
