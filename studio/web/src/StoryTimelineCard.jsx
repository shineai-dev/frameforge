import React, { useMemo, useState } from 'react';

function fmtTime(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

function parsePromptSubBeats(text) {
  if (!text) return [];
  const src = String(text);
  const out = [];
  // Match English "From 0.00 to 2.00 seconds, ..." or Chinese "0-2秒：..."
  const enRe = /From\s+(\d+(?:\.\d+)?)\s+to\s+(\d+(?:\.\d+)?)\s*(?:seconds?|secs?|s)\s*[,:]?\s*([^.\n]+(?:\.[^.\n]+)?)/gi;
  let m;
  while ((m = enRe.exec(src)) !== null) {
    out.push({ start: Number(m[1]), end: Number(m[2]), desc: m[3].trim() });
  }
  if (out.length > 0) return out;
  const zhRe = /(\d+(?:\.\d+)?)\s*[-–~]\s*(\d+(?:\.\d+)?)\s*秒[：:，,\s]*([^；;\n。]+)/g;
  while ((m = zhRe.exec(src)) !== null) {
    out.push({ start: Number(m[1]), end: Number(m[2]), desc: m[3].trim() });
  }
  return out;
}

function synthesizeTimeline(sb, gridSec = 0) {
  if (!sb) return '';
  const lines = [];
  if (sb.title) lines.push(`【片名】${sb.title}`);
  if (sb.logline) lines.push(`【一句话剧情】${sb.logline}`);
  if (sb.style_anchor?.description_zh || sb.style) {
    lines.push(`【整体画风】${sb.style_anchor?.description_zh || sb.style}`);
  }
  const shots = sb.shots || [];
  if (shots.length > 0) {
    lines.push('');
    lines.push('【1–2s 细分时间线画面脚本（1s 爆发/转折，可自由合并为 2s 连招）】');
    let cur = 0;
    shots.forEach((s, idx) => {
      const dur = Math.max(1, Math.round(Number(s.duration_sec) || 6));
      const shotStart = cur;
      const shotEnd = cur + dur;
      cur = shotEnd;
      const title = s.title || s.id || `镜 ${idx + 1}`;
      const cam = s.camera_zh ? ` | 运镜：${s.camera_zh}` : '';
      lines.push(`\n【${s.id || `shot_${idx + 1}`} · ${fmtTime(shotStart)}–${fmtTime(shotEnd)}（${dur}s）】${title}${cam}`);

      if (gridSec > 0) {
        // Explicit 1s or 2s grid scaffold requested by user
        for (let t = 0; t < dur; t += gridSec) {
          const e = Math.min(dur, t + gridSec);
          const absS = fmtTime(shotStart + t);
          const absE = fmtTime(shotStart + e);
          const hint = t === 0 && s.action_beats?.start
            ? s.action_beats.start
            : (e >= dur && s.action_beats?.end ? s.action_beats.end : (t > 0 && t < dur - gridSec && s.action_beats?.peak ? s.action_beats.peak : '待补充具体招式/景别变化（可合并相邻 1s 为 2s）'));
          lines.push(`  · ${absS}–${absE}（镜内 ${t}-${e}s）[景别/动作] ${String(hint).replace(/\s+/g, ' ').trim()}`);
        }
      } else if (Array.isArray(s.timeline_beats) && s.timeline_beats.length > 0) {
        s.timeline_beats.forEach((b) => {
          const bs = Number(b.start_sec ?? b.start ?? 0);
          const be = Number(b.end_sec ?? b.end ?? bs + 1);
          const camTag = b.camera_zh || b.camera ? `[${b.camera_zh || b.camera}] ` : '';
          const act = b.action_zh || b.action || b.desc || '';
          lines.push(`  · ${fmtTime(shotStart + bs)}–${fmtTime(shotStart + be)}（镜内 ${bs}-${be}s）${camTag}${act}`);
        });
      } else {
        const parsed = parsePromptSubBeats(s.prompt_zh) || [];
        const beats = parsed.length > 0 ? parsed : parsePromptSubBeats(s.prompt);
        if (beats.length > 0) {
          beats.forEach((b) => {
            lines.push(`  · ${fmtTime(shotStart + b.start)}–${fmtTime(shotStart + b.end)}（镜内 ${b.start}-${b.end}s）${b.desc}`);
          });
        } else {
          const visual = s.prompt_zh || s.action_beats_zh || s.camera_zh || s.prompt || '';
          const shortVisual = String(visual).replace(/\s+/g, ' ').trim();
          const dlg = s.dialogue ? ` | 台词：「${s.dialogue}」` : '';
          lines.push(`  · ${fmtTime(shotStart)}–${fmtTime(shotEnd)}（未拆细分拍，建议点右上角「按 1s/2s 展开」）${shortVisual}${dlg}`);
        }
      }
    });
  }
  return lines.join('\n');
}

export default function StoryTimelineCard({
  draft,
  onChangeTimeline,
  onSaveAndNotify,
  onApproveAndNext,
  saving,
}) {
  const [busy, setBusy] = useState(false);
  const synthesized = useMemo(() => synthesizeTimeline(draft, 0), [draft]);
  const rawVal = typeof draft?.story_timeline === 'string' ? draft.story_timeline : '';
  const displayVal = rawVal || synthesized;
  const isSynthesizedPreview = !rawVal && Boolean(synthesized);

  const handleSaveNotify = async () => {
    setBusy(true);
    try {
      await onSaveAndNotify(displayVal);
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async () => {
    setBusy(true);
    try {
      await onApproveAndNext(displayVal);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-2xl bg-[#131722] border border-indigo-500/35 p-4 space-y-3 mb-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-sm font-semibold text-white">📖 全局剧情与 1–2s 细分时间线脚本</span>
          <span className="px-2 py-0.5 rounded-full bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 text-[11px]">
            1s 爆发 · 2s 合并 · 防单调
          </span>
          {isSynthesizedPreview && (
            <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 text-[10px]">
              已按当前分镜自动汇总预览
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            onClick={() => onChangeTimeline(synthesizeTimeline(draft, 1))}
            title="按每秒 1 拍展开网格，便于精细编排冲击/反应/切换，不满意可手动把相邻 1s 合并为 2s"
            className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-sky-300 border border-slate-700 cursor-pointer"
          >
            ✂️ 按 1s 网格展开
          </button>
          <button
            type="button"
            onClick={() => onChangeTimeline(synthesizeTimeline(draft, 2))}
            title="按每 2 秒 1 拍合并展开，适合连招、运镜与对白节奏"
            className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-violet-300 border border-slate-700 cursor-pointer"
          >
            🔗 按 2s 合并展开
          </button>
          {synthesized && rawVal && (
            <button
              type="button"
              onClick={() => onChangeTimeline(synthesized)}
              className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-300 border border-slate-700 cursor-pointer"
            >
              🔄 还原自动汇总
            </button>
          )}
        </div>
      </div>

      <p className="text-[11px] text-slate-400 leading-relaxed">
        支持 <strong>1s 精细爆发拍</strong>（如 <code className="text-slate-300">00:00–00:01</code> 闪避/受击/特写）与 <strong>合并 2s 持续拍</strong>（如 <code className="text-slate-300">00:01–00:03</code> 连招/运镜）自由混排。直接修改下方文本即可让主 Agent 同步把每一拍翻译成 MiniMax-H3 的 <code className="text-slate-300">From X.XX to Y.YY seconds</code> 精准时间指令。
      </p>

      <textarea
        rows={11}
        value={displayVal}
        onChange={(e) => onChangeTimeline(e.target.value)}
        placeholder="示例：&#10;【shot_01 · 00:00–00:08（8s）】云台交锋&#10;  · 00:00–00:01（镜内 0-1s）[特写] 喜羊羊指尖凝聚青光法阵&#10;  · 00:01–00:03（镜内 1-3s）[低机位急推] 沸羊羊顶盾冲破剑雨火花四溅&#10;  · 00:03–00:04（镜内 3-4s）[冲击帧] 盾面弹飞光弹震碎地面玉砖&#10;  · 00:04–00:06（镜内 4-6s）[360°环绕] 战锤横扫轰碎结界&#10;  · 00:06–00:08（镜内 6-8s）[拉远定格] 喜羊羊后空翻升空蓄力对峙"
        className="w-full rounded-xl bg-slate-950/90 border border-slate-700/80 focus:border-indigo-500 focus:outline-none px-3 py-2.5 text-xs text-slate-100 leading-relaxed font-sans"
      />

      <div className="flex flex-wrap items-center justify-end gap-2">
        <button
          type="button"
          disabled={busy || saving}
          onClick={handleSaveNotify}
          className="px-3.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold cursor-pointer"
        >
          {busy ? '提交中…' : '🚀 保存剧情并通知 Agent 同步分镜'}
        </button>
        <button
          type="button"
          disabled={busy || saving}
          onClick={handleApprove}
          className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-semibold cursor-pointer"
        >
          ✅ 剧情通过，进入下一步
        </button>
      </div>
    </div>
  );
}
