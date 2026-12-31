import React, { useMemo, useState } from 'react';

function fmtTime(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

function synthesizeTimeline(sb) {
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
    lines.push('【时间线画面脚本】');
    let cur = 0;
    shots.forEach((s, idx) => {
      const dur = Number(s.duration_sec) || 6;
      const startStr = fmtTime(cur);
      const endStr = fmtTime(cur + dur);
      cur += dur;
      const title = s.title || s.id || `镜 ${idx + 1}`;
      const visual = s.prompt_zh || s.action_beats_zh || s.camera_zh || s.prompt || '';
      const shortVisual = String(visual).replace(/\s+/g, ' ').trim();
      const dlg = s.dialogue ? ` | 台词：「${s.dialogue}」` : '';
      lines.push(`${startStr}–${endStr} [${s.id || `shot_${idx + 1}`} · ${title}] ${shortVisual}${dlg}`);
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
  const synthesized = useMemo(() => synthesizeTimeline(draft), [draft]);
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
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-white">📖 全局剧情与时间线画面脚本</span>
          <span className="px-2 py-0.5 rounded-full bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 text-[11px]">
            纯文本 · 先看画面感再出图
          </span>
          {isSynthesizedPreview && (
            <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 text-[10px]">
              已按当前分镜自动汇总预览
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {synthesized && rawVal && (
            <button
              type="button"
              onClick={() => onChangeTimeline(synthesized)}
              className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-300 border border-slate-700 cursor-pointer"
            >
              🔄 从分镜重新汇总
            </button>
          )}
        </div>
      </div>

      <p className="text-[11px] text-slate-400 leading-relaxed">
        用自然语言写清每一秒的画面、动作、景别和情绪转折。你可以直接在这里改剧情、加高潮或删单调镜头，点右侧按钮即可直接唤醒主 Agent 同步更新分镜。
      </p>

      <textarea
        rows={8}
        value={displayVal}
        onChange={(e) => onChangeTimeline(e.target.value)}
        placeholder="示例：&#10;00:00–00:08 [镜1 · 剑气破云] 雾气缭绕的竹林山巅，镜头低机位推进..."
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
