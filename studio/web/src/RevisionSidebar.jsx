import React, { useEffect, useState } from 'react';
import GpuTelemetryChart from './GpuTelemetryChart';

const TARGET_TYPE_BADGES = {
  script: '整片剧本',
  rhythm: '节奏/高光',
  cast_image: '角色定妆',
  cast_voice: '角色定音',
  bgm: '背景音乐',
  keyframe: '关键帧',
  shot_video: '分镜视频',
  general: '通用意见',
};

const GATE_LABELS = {
  gate_1_design: 'Gate 1 · 剧情与分镜设计审片',
  gate_2a_cast: 'Gate 2A · 角色定妆与定音审片',
  gate_2b_keyframes: 'Gate 2B · 关键帧审片',
  gate_3_2_audio: 'Gate 3.2 · 音频热审',
  gate_3_3_rep: 'Gate 3.3 · 单镜先验热审',
  gate_3_5_shots: 'Gate 3.5 · 全片热审',
  cold_review: '本地审片待命中（0 CU）',
  hot_review: '云端热机审查中',
};

function formatClock(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

export default function RevisionSidebar({
  revisions,
  reviewSession,
  gpuTelemetry,
  renderedShotCount,
  blueprintDirty,
  blueprintSaving,
  rawJsonMode,
  onSaveBlueprint,
  onDiscardBlueprint,
  onToggleRawJson,
  onAddQuickNote,
  onUpdateItem,
  onDeleteItem,
  onExtendReview,
  onReviewAction,
  onOpenScriptRevise,
  collapsed,
  onToggleCollapse,
}) {
  const [extendMins, setExtendMins] = useState(2);
  const [quickText, setQuickText] = useState('');
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [editingId, setEditingId] = useState(null);
  const [editPrompt, setEditPrompt] = useState('');
  const [editComment, setEditComment] = useState('');
  const [showHistory, setShowHistory] = useState(false);

  useEffect(() => {
    if (!reviewSession?.active || !reviewSession?.deadline_at) return undefined;
    const t = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(t);
  }, [reviewSession?.active, reviewSession?.deadline_at]);

  const rounds = revisions?.rounds || [];
  const curRoundNum = revisions?.current_round || 1;
  const curRound = rounds.find((r) => r.round === curRoundNum) || { round: curRoundNum, status: 'collecting', items: [] };
  const historyRounds = rounds.filter((r) => r.round !== curRoundNum).slice().reverse();
  const pendingItems = (curRound.items || []).filter((it) => it.status !== 'resolved');

  const isColdReview = Boolean(reviewSession?.active && (reviewSession?.cold_review || !reviewSession?.deadline_at));
  const deadlineMs = reviewSession?.deadline_at ? Date.parse(reviewSession.deadline_at) : 0;
  const liveRemainingSec = reviewSession?.active && !isColdReview && deadlineMs > 0
    ? Math.max(0, Math.round((deadlineMs - nowMs) / 1000))
    : 0;
  const isShutdownPaused = reviewSession?.user_action === 'shutdown_and_pause';
  const isReviewEnded = !reviewSession?.active && (reviewSession?.user_action === 'ended' || reviewSession?.user_action === 'finish_review');
  const isRoundSubmitted = curRound.status === 'submitted' || reviewSession?.user_action === 'submit_round';

  if (collapsed) {
    return (
      <aside className="hidden lg:flex flex-col items-center py-3 w-11 shrink-0 rounded-2xl bg-[#131722] border border-slate-800 gap-3 self-start sticky top-16">
        <button
          type="button"
          onClick={onToggleCollapse}
          title="展开蓝图总控与修订侧边栏"
          className="w-8 h-8 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs cursor-pointer"
        >
          «
        </button>
        {blueprintDirty && (
          <span className="w-2.5 h-2.5 rounded-full bg-amber-400 animate-pulse" title="有未保存的蓝图修改" />
        )}
        {pendingItems.length > 0 && (
          <span className="px-1.5 py-0.5 rounded-full bg-amber-400 text-black text-[10px] font-bold">
            {pendingItems.length}
          </span>
        )}
        <div className="text-[10px] text-indigo-300 [writing-mode:vertical-rl] tracking-widest">第{curRoundNum}次修订</div>
      </aside>
    );
  }

  const handleQuickSubmit = async (e) => {
    e.preventDefault();
    if (!quickText.trim()) return;
    await onAddQuickNote(quickText.trim());
    setQuickText('');
  };

  const startEdit = (item) => {
    setEditingId(item.id);
    setEditPrompt(item.prompt || '');
    setEditComment(item.comment || '');
  };

  const saveEdit = async (itemId) => {
    await onUpdateItem(itemId, { prompt: editPrompt, comment: editComment });
    setEditingId(null);
  };

  return (
    <aside className="w-full lg:w-80 xl:w-[340px] shrink-0 space-y-3.5 self-start lg:sticky lg:top-16 lg:max-h-[calc(100vh-5rem)] lg:overflow-y-auto">
      {/* TOP CARD: Elevated Director Blueprint Control Console (Point 2!) */}
      <div className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2.5 text-xs">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-white">导演蓝图总控台</span>
            {blueprintDirty ? (
              <span className="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/40 text-[10px]">
                未保存
              </span>
            ) : (
              <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[10px]">
                已同步
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onToggleCollapse}
            title="折叠右侧栏"
            className="hidden lg:inline-block px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-400 cursor-pointer"
          >
            »
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onToggleRawJson}
            className={`px-2.5 py-1.5 rounded-lg border text-[11px] transition cursor-pointer ${
              rawJsonMode
                ? 'bg-indigo-600/30 border-indigo-400 text-indigo-200'
                : 'bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800'
            }`}
          >
            {rawJsonMode ? '退出 JSON' : 'JSON 源码'}
          </button>
          {blueprintDirty && (
            <button
              type="button"
              onClick={onDiscardBlueprint}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-[11px] text-slate-400 border border-slate-700 cursor-pointer"
            >
              放弃
            </button>
          )}
          <button
            type="button"
            disabled={!blueprintDirty || blueprintSaving}
            onClick={onSaveBlueprint}
            className={`flex-1 py-1.5 rounded-lg text-[11px] font-semibold transition cursor-pointer ${
              blueprintDirty ? 'bg-indigo-600 hover:bg-indigo-500 text-white' : 'bg-slate-800 text-slate-500 cursor-not-allowed'
            }`}
          >
            {blueprintSaving ? '保存中…' : '保存全部修改'}
          </button>
        </div>
      </div>

      {/* GPU & VRAM TELEMETRY CARD (Between Blueprint Console & Revision Panel) */}
      <GpuTelemetryChart telemetry={gpuTelemetry} compact />

      {/* MAIN REVISION PANEL CARD */}
      <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm font-semibold text-white">审片修订面板</span>
          <span className="px-2 py-0.5 rounded-full bg-indigo-600/25 text-indigo-300 border border-indigo-500/40 text-[11px] font-medium">
            第 {curRoundNum} 次修订
          </span>
        </div>

        {/* Cloud Hot-Review Sliding Countdown & Doorbell Status Panel */}
        {isShutdownPaused ? (
          <div className="rounded-xl bg-amber-950/40 border border-amber-500/40 p-3 space-y-2 text-xs">
            <div className="font-semibold text-amber-300">⏸️ 已申请先关机 · 慢改模式（门铃已通知）</div>
            <p className="text-[11px] text-amber-200/80 leading-relaxed">
              已通过门铃通知导演 Agent 释放云端 GPU（0 CU/h）。你可以慢慢整理修订意见，填完后点下方「提交并唤醒导演」即可立即触发继续。
            </p>
          </div>
        ) : isReviewEnded ? (
          <div className="rounded-xl bg-emerald-950/35 border border-emerald-500/40 p-3 space-y-1.5 text-xs">
            <div className="font-semibold text-emerald-300">✅ 本阶段审查已结束 · 已按铃通知导演继续</div>
            <p className="text-[11px] text-emerald-200/75 leading-relaxed">
              导演 Agent 已收到结束审查门铃信号，将自动进入下一制作阶段。
            </p>
          </div>
        ) : isRoundSubmitted && !reviewSession?.active ? (
          <div className="rounded-xl bg-cyan-950/40 border border-cyan-500/45 p-3 space-y-1.5 text-xs">
            <div className="font-semibold text-cyan-200">🔔 已提交第 {curRoundNum} 次修订 · 等待导演 Agent 执行</div>
            <p className="text-[11px] text-cyan-200/75 leading-relaxed">
              已瞬间按响导演门铃，导演正在按本轮修订意见修改蓝图/资产。
            </p>
          </div>
        ) : reviewSession?.active && isColdReview ? (
          <div className="rounded-xl bg-emerald-950/35 border border-emerald-500/45 p-3 space-y-2.5 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="text-emerald-200 font-semibold">
                🔔 {GATE_LABELS[reviewSession.gate] || '审片待命中'}
              </span>
              <span className="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 text-[10px] font-semibold">
                0 CU · 无限等待
              </span>
            </div>
            <div className="text-[11px] text-slate-300 leading-relaxed">
              主 Agent 门铃正在静默等待中（无倒计时、不消耗算力）。修改完意见后点击下方按钮即可<strong>瞬间唤醒主 Agent</strong>。
            </div>
            {pendingItems.length > 0 ? (
              <button
                type="button"
                onClick={() => onReviewAction('submit_round')}
                className="w-full py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold cursor-pointer shadow"
              >
                🚀 提交本轮修订（{pendingItems.length} 条）并唤醒 Agent
              </button>
            ) : (
              <button
                type="button"
                onClick={() => onReviewAction('finish_review')}
                className="w-full py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold cursor-pointer shadow"
              >
                ✅ 无意见，确认通过进入下一步
              </button>
            )}
          </div>
        ) : reviewSession?.active ? (
          <div className="rounded-xl bg-indigo-950/40 border border-indigo-500/50 p-3 space-y-2.5 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="text-indigo-200 font-semibold">
                🟢 {GATE_LABELS[reviewSession.gate] || '审查进行中'} · 门铃已连接
              </span>
              <span className={`font-mono text-base font-bold ${liveRemainingSec <= 30 ? 'text-rose-400 animate-pulse' : 'text-emerald-300'}`}>
                {formatClock(liveRemainingSec)}
              </span>
            </div>
            <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-indigo-500 to-emerald-400 transition-all"
                style={{ width: `${Math.min(100, (liveRemainingSec / 300) * 100)}%` }}
              />
            </div>
            <div className="text-[11px] text-slate-400 leading-relaxed">
              点击「提交本轮修订」或「无意见，确认通过」将通过门铃<strong>立即唤醒导演 Agent</strong>；倒计时归零自动继续。
            </div>

            <div className="flex items-center gap-1.5">
              <select
                value={extendMins}
                onChange={(e) => setExtendMins(Number(e.target.value))}
                className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-xs text-slate-200"
              >
                {[1, 2, 3, 4, 5].map((m) => (
                  <option key={m} value={m}>+{m} 分钟</option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => onExtendReview(extendMins)}
                className="flex-1 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 cursor-pointer"
              >
                延长等待（上限 5 分钟）
              </button>
            </div>

            <div className="grid grid-cols-2 gap-1.5 pt-0.5">
              <button
                type="button"
                onClick={() => onReviewAction('shutdown_and_pause')}
                className="py-1.5 rounded-lg bg-rose-950/60 hover:bg-rose-900/70 text-rose-200 border border-rose-500/40 text-[11px] font-medium cursor-pointer"
              >
                🔌 先关机，慢慢改
              </button>
              <button
                type="button"
                onClick={() => onReviewAction(pendingItems.length > 0 ? 'submit_round' : 'finish_review')}
                className="py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-semibold cursor-pointer"
              >
                {pendingItems.length > 0 ? `🚀 提交本轮 (${pendingItems.length})` : '✅ 无意见，进入下一步'}
              </button>
            </div>
          </div>
        ) : (
          <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3 space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-300 font-medium">🔔 全程门铃控制（0 CU · 随时唤醒 Agent）</span>
              <button
                type="button"
                onClick={onOpenScriptRevise}
                className={`px-2 py-0.5 rounded border text-[11px] cursor-pointer ${
                  renderedShotCount > 0
                    ? 'bg-amber-950/50 hover:bg-amber-900/60 text-amber-300 border-amber-500/40'
                    : 'bg-indigo-600/25 hover:bg-indigo-600/40 text-indigo-300 border-indigo-500/30'
                }`}
              >
                {renderedShotCount > 0 ? '⚠️ 重写整片剧本' : '✏️ AI 修订剧本'}
              </button>
            </div>
            {pendingItems.length > 0 ? (
              <div className="space-y-1">
                <button
                  type="button"
                  onClick={() => onReviewAction('submit_round')}
                  className="w-full py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold cursor-pointer"
                >
                  🚀 提交第 {curRoundNum} 次修订 ({pendingItems.length} 项) 并唤醒 Agent
                </button>
                <div className="text-[10px] text-slate-400">若导演在线监听将立即唤醒；离线则会暂存队列，下次对话自动读取。</div>
              </div>
            ) : (
              <div className="space-y-1">
                <button
                  type="button"
                  onClick={() => onReviewAction('finish_review')}
                  className="w-full py-1.5 rounded-lg bg-emerald-700/80 hover:bg-emerald-600 text-white text-xs font-semibold cursor-pointer"
                >
                  ✅ 无意见，确认通过并通知 Agent 进入下一步
                </button>
                <div className="text-[10px] text-slate-400">无修订意见时可直接点击通知主 Agent 继续下一阶段。</div>
              </div>
            )}
          </div>
        )}

        {/* Current Round Revision Items List */}
        <div className="space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-300">本轮修改列表（{curRound.items?.length || 0} 项）</span>
            <span className="text-[11px] text-slate-500">
              {curRound.status === 'submitted' ? '已提交待 Agent 处理' : '收集中'}
            </span>
          </div>

          {(curRound.items || []).length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-800 p-4 text-center text-[11px] text-slate-500">
              暂无修改项。点击任意剧本、高光、角色、BGM、关键帧或分镜上的「重新生成 / AI 修订」即可加入本轮修订。
            </div>
          ) : (
            <div className="space-y-2">
              {curRound.items.map((item) => {
                const isEditing = editingId === item.id;
                return (
                  <div key={item.id} className="rounded-xl bg-slate-900/80 border border-slate-800 p-2.5 space-y-1.5 text-xs">
                    <div className="flex items-center justify-between gap-1.5">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="px-1.5 py-0.5 rounded bg-indigo-600/20 text-indigo-300 text-[10px] shrink-0">
                          {TARGET_TYPE_BADGES[item.target_type] || item.target_type}
                        </span>
                        <strong className="text-slate-100 truncate">{item.target_label}</strong>
                      </div>
                      <span className={`text-[10px] shrink-0 ${item.status === 'resolved' ? 'text-emerald-400' : 'text-amber-300'}`}>
                        {item.status === 'resolved' ? '✓ 已采纳' : '待处理'}
                      </span>
                    </div>

                    {isEditing ? (
                      <div className="space-y-1.5 pt-1">
                        <textarea
                          rows={2}
                          value={editComment}
                          onChange={(e) => setEditComment(e.target.value)}
                          placeholder="给 AI 的修订意见"
                          className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-100"
                        />
                        <textarea
                          rows={2}
                          value={editPrompt}
                          onChange={(e) => setEditPrompt(e.target.value)}
                          placeholder="生成提示词（可选）"
                          className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-200 font-mono"
                        />
                        <div className="flex justify-end gap-1.5">
                          <button type="button" onClick={() => setEditingId(null)} className="px-2 py-0.5 rounded bg-slate-800 text-slate-400 text-[11px] cursor-pointer">取消</button>
                          <button type="button" onClick={() => saveEdit(item.id)} className="px-2 py-0.5 rounded bg-indigo-600 text-white text-[11px] cursor-pointer">保存</button>
                        </div>
                      </div>
                    ) : (
                      <>
                        {item.comment && <div className="text-[11px] text-slate-200 leading-relaxed">意见：{item.comment}</div>}
                        {item.prompt && (
                          <div className="text-[11px] text-slate-400 bg-slate-950/70 rounded-lg p-1.5 line-clamp-3 font-mono">
                            提示词：{item.prompt}
                          </div>
                        )}
                        {item.provider_override && (
                          <div className="text-[10px] text-sky-300">切换方案 → {item.provider_override}</div>
                        )}
                        {item.status !== 'resolved' && (
                          <div className="flex justify-end gap-2 pt-0.5 text-[11px]">
                            <button type="button" onClick={() => startEdit(item)} className="text-indigo-400 hover:underline cursor-pointer">编辑</button>
                            <button type="button" onClick={() => onDeleteItem(item.id)} className="text-rose-400 hover:underline cursor-pointer">撤回</button>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Quick General Revision Input */}
        <form onSubmit={handleQuickSubmit} className="space-y-1.5 border-t border-slate-800 pt-3">
          <textarea
            rows={2}
            value={quickText}
            onChange={(e) => setQuickText(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') handleQuickSubmit(e);
            }}
            placeholder="快速补充一条通用修订意见…（Ctrl+Enter 加入）"
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 resize-none"
          />
          <button type="submit" className="w-full py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
            + 加入第 {curRoundNum} 次修订
          </button>
        </form>

        {/* Collapsible Historical Revision Rounds */}
        {historyRounds.length > 0 && (
          <div className="border-t border-slate-800 pt-2.5 space-y-2">
            <button
              type="button"
              onClick={() => setShowHistory((v) => !v)}
              className="w-full flex items-center justify-between text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
            >
              <span>历史修订记录（共 {historyRounds.length} 轮）</span>
              <span>{showHistory ? '▲' : '▼'}</span>
            </button>
            {showHistory && (
              <div className="space-y-2">
                {historyRounds.map((hr) => (
                  <div key={hr.round} className="rounded-xl bg-slate-950/60 border border-slate-800/80 p-2.5 space-y-1.5 text-[11px]">
                    <div className="flex items-center justify-between text-slate-300 font-medium">
                      <span>第 {hr.round} 次修订</span>
                      <span className="text-emerald-400">已完成 ({hr.items?.length || 0} 项)</span>
                    </div>
                    {(hr.items || []).map((it) => (
                      <div key={it.id} className="text-slate-400 pl-2 border-l border-slate-700">
                        <span className="text-slate-300">[{it.target_label}]</span> {it.comment || it.prompt}
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
