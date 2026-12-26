import React from 'react';
import { PHASE_LABELS, STATUS_LABELS, labelOf } from './labels';

export default function LeftSidebar({
  storyboard,
  state,
  assets,
  cuReport,
  revisions,
  activeTab,
  viewMode,
  onNavigateShot,
  onNavigateSection,
  collapsed,
  onToggleCollapse,
}) {
  const shots = storyboard?.shots || [];
  const cast = storyboard?.cast || [];
  const bgmSegments = storyboard?.bgm_segments || [];
  const curRound = (revisions?.rounds || []).find((r) => r.round === revisions?.current_round) || { items: [] };
  const pendingByTarget = {};
  for (const it of curRound.items || []) {
    if (it.status !== 'resolved') {
      pendingByTarget[it.target_id] = (pendingByTarget[it.target_id] || 0) + 1;
    }
  }
  const doneCnt = Object.values(state?.shots || {}).filter((x) => x.status === 'done').length;
  const pct = shots.length ? Math.round((doneCnt / shots.length) * 100) : 0;

  if (collapsed) {
    return (
      <aside className="hidden xl:flex flex-col items-center py-3 w-11 shrink-0 rounded-2xl bg-[#131722] border border-slate-800 gap-3 self-start sticky top-16">
        <button
          type="button"
          onClick={onToggleCollapse}
          title="展开制片大纲导航"
          className="w-8 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs cursor-pointer"
        >
          »
        </button>
        <div className="text-[10px] text-slate-400 [writing-mode:vertical-rl] tracking-widest">大纲导航</div>
      </aside>
    );
  }

  return (
    <aside className="hidden xl:flex flex-col w-60 shrink-0 rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-4 self-start sticky top-16 max-h-[calc(100vh-5rem)] overflow-y-auto">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-white">制片大纲与导航</span>
        <button
          type="button"
          onClick={onToggleCollapse}
          title="折叠左侧栏"
          className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-400 cursor-pointer"
        >
          «
        </button>
      </div>

      {/* Stage & Progress Mini Card */}
      <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-2.5 space-y-2 text-[11px]">
        <div className="flex items-center justify-between">
          <span className="text-slate-400">当前阶段</span>
          <span className="text-indigo-300 font-medium">{labelOf(PHASE_LABELS, state?.phase || 'draft')}</span>
        </div>
        <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
          <div className="h-full bg-gradient-to-r from-indigo-500 to-sky-400" style={{ width: `${pct}%` }} />
        </div>
        <div className="flex items-center justify-between text-slate-400">
          <span>进度 {doneCnt}/{shots.length} 镜</span>
          <span>{cuReport ? `${cuReport.consumed_cu} CU` : '0 CU'}</span>
        </div>
      </div>

      {/* Shot Outline Tree */}
      <div className="space-y-1.5">
        <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider px-1">分镜目录 ({shots.length})</div>
        <div className="space-y-1">
          {shots.map((s) => {
            const st = state?.shots?.[s.id]?.status || (assets?.shot_videos?.[s.id] ? 'done' : 'pending');
            const dot =
              st === 'done' || st === 'skipped_resume'
                ? 'bg-emerald-400'
                : st === 'running'
                  ? 'bg-sky-400 animate-pulse'
                  : 'bg-slate-600';
            const fbCnt = pendingByTarget[s.id] || 0;
            return (
              <button
                key={s.id}
                type="button"
                onClick={() => onNavigateShot(s.id)}
                title={`${s.id} · ${s.title} (${labelOf(STATUS_LABELS, st)})`}
                className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/80 transition flex items-center justify-between gap-1.5 text-xs cursor-pointer"
              >
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className={`w-2 h-2 rounded-full shrink-0 ${dot}`} />
                  <span className="font-mono text-[11px] text-indigo-300 shrink-0">{s.id}</span>
                  <span className="text-slate-300 truncate">{s.title}</span>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  {s.representative && <span className="text-[10px]" title="先验代表镜">⭐</span>}
                  {fbCnt > 0 && (
                    <span className="px-1.5 py-0.2 rounded-full bg-amber-400 text-black text-[9px] font-bold">
                      {fbCnt}
                    </span>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Cast Assets Index */}
      <div className="space-y-1.5">
        <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider px-1">角色资产 ({cast.length})</div>
        {cast.length === 0 ? (
          <div className="text-[11px] text-slate-600 px-1">暂无角色</div>
        ) : (
          <div className="space-y-1">
            {cast.map((c) => {
              const hasImg = Boolean(assets?.cast_images?.[c.id]);
              const hasVoice = Boolean(assets?.cast_voices?.[c.id]);
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => onNavigateSection('storyboard', `cast-${c.id}`)}
                  className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/80 transition flex items-center justify-between gap-1.5 text-xs cursor-pointer"
                >
                  <span className="text-slate-200 truncate">{c.name}</span>
                  <div className="flex items-center gap-1 text-[10px] shrink-0">
                    <span className={hasImg ? 'text-emerald-400' : 'text-slate-600'} title="定妆照">🖼</span>
                    <span className={hasVoice ? 'text-emerald-400' : 'text-slate-600'} title="定音">🎙</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* BGM & Reference Shortcuts */}
      <div className="space-y-1.5 border-t border-slate-800 pt-2.5">
        <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider px-1">快捷跳转</div>
        <button
          type="button"
          onClick={() => onNavigateSection('design', 'top')}
          className={`w-full text-left px-2 py-1.5 rounded-lg text-xs cursor-pointer ${
            viewMode === 'steps' && activeTab === 'design' ? 'bg-indigo-600/20 text-indigo-200' : 'text-slate-300 hover:bg-slate-800/80'
          }`}
        >
          📝 剧本与全局方案
        </button>
        <button
          type="button"
          onClick={() => onNavigateSection('storyboard', 'bgm-section')}
          className="w-full text-left px-2 py-1.5 rounded-lg text-xs text-slate-300 hover:bg-slate-800/80 cursor-pointer flex items-center justify-between"
        >
          <span>🎵 背景音乐 ({bgmSegments.length})</span>
          <span className="text-[10px] text-slate-500">
            {bgmSegments.length === 0 ? '无' : `${Object.keys(assets?.bgm_files || {}).length}/${bgmSegments.length}`}
          </span>
        </button>
        {storyboard?.remake?.rea_dir && (
          <button
            type="button"
            onClick={() => onNavigateSection('design', 'rea-reference')}
            className="w-full text-left px-2 py-1.5 rounded-lg text-xs text-violet-300 hover:bg-violet-950/40 cursor-pointer"
          >
            🎬 rea-video 原片对照
          </button>
        )}
        <button
          type="button"
          onClick={() => onNavigateSection('final', 'top')}
          className={`w-full text-left px-2 py-1.5 rounded-lg text-xs cursor-pointer ${
            viewMode === 'steps' && activeTab === 'final' ? 'bg-indigo-600/20 text-indigo-200' : 'text-slate-300 hover:bg-slate-800/80'
          }`}
        >
          🎞️ 成片与 CU 账单
        </button>
      </div>
    </aside>
  );
}
