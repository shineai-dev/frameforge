import React, { useEffect, useState } from 'react';

export default function RegenerateModal({ config, onClose, onConfirm }) {
  const [mode, setMode] = useState('ai_revise'); // 'ai_revise' | 'regenerate'
  const [comment, setComment] = useState('');
  const [prompt, setPrompt] = useState('');
  const [provider, setProvider] = useState('');
  const [markPending, setMarkPending] = useState(true);
  const [showRefPrompt, setShowRefPrompt] = useState(false);
  const [ackDanger, setAckDanger] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!config) return;
    setMode(config.defaultMode || (config.targetType === 'script' ? 'ai_revise' : 'ai_revise'));
    setComment('');
    setPrompt(config.currentPrompt || '');
    setProvider(config.currentProvider || '');
    setMarkPending(config.targetType !== 'script');
    setShowRefPrompt(false);
    setAckDanger(false);
  }, [config]);

  if (!config) return null;

  const renderedWarningCount = Number(config.renderedWarningCount || 0);
  const needsDangerAck = config.targetType === 'script' && renderedWarningCount > 0;
  const canSubmit =
    !submitting &&
    (!needsDangerAck || ackDanger) &&
    (mode === 'ai_revise' ? Boolean(comment.trim()) : Boolean(prompt.trim()));

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!canSubmit) return;
    setSubmitting(true);
    try {
      await onConfirm({
        target_type: config.targetType,
        target_id: config.targetId,
        target_label: config.targetLabel,
        mode,
        comment: comment.trim(),
        prompt: mode === 'regenerate' ? prompt.trim() : '',
        provider_override: provider && provider !== config.currentProvider ? provider : '',
        mark_pending: markPending,
      });
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4" onClick={onClose}>
      <form
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg rounded-2xl bg-[#131722] border border-indigo-500/50 shadow-2xl p-5 space-y-4 text-xs"
      >
        <div className="flex items-center justify-between gap-2">
          <div>
            <h3 className="text-base font-bold text-white">🔄 修订 / 重新生成：{config.targetLabel}</h3>
            <p className="text-[11px] text-slate-400 mt-0.5">提交后会加入右侧「当前修订轮次」，热审倒计时自动续期 2 分钟</p>
          </div>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-white px-2 py-1 rounded hover:bg-slate-800 cursor-pointer">
            ✕
          </button>
        </div>

        {/* High-risk Warning Banner when revising whole script after shots are already rendered */}
        {needsDangerAck && (
          <div className="rounded-xl bg-rose-950/60 border border-rose-500/50 p-3 space-y-2 text-rose-100">
            <div className="font-semibold text-rose-300">
              ⚠️ 高风险提醒：当前已有 {renderedWarningCount} 个分镜完成视频渲染！
            </div>
            <p className="text-[11px] text-rose-200/90 leading-relaxed">
              修改整片剧本通常会导致已渲染的分镜失效、丢弃之前生成的视频内容并重新消耗云端算力。如果只想微调某几个画面或声音，建议取消并在对应分镜卡片上单独点「重新生成」。
            </p>
            <label className="flex items-center gap-2 text-[11px] text-amber-200 font-medium cursor-pointer pt-0.5">
              <input type="checkbox" checked={ackDanger} onChange={(e) => setAckDanger(e.target.checked)} />
              <span>我已知晓将可能导致重新渲染并丢弃之前的视频内容，仍要修改整片剧本</span>
            </label>
          </div>
        )}

        {/* Differentiated Mode Switch */}
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => setMode('ai_revise')}
            className={`py-2.5 px-3 rounded-xl border text-left transition cursor-pointer ${
              mode === 'ai_revise' ? 'bg-indigo-600/25 border-indigo-400 text-white' : 'bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200'
            }`}
          >
            <div className="font-semibold">✨ 提意见让 AI 修订</div>
            <div className="text-[10px] opacity-80 mt-0.5">只说大白话要求，AI 自动改写专业提示词</div>
          </button>
          <button
            type="button"
            onClick={() => setMode('regenerate')}
            className={`py-2.5 px-3 rounded-xl border text-left transition cursor-pointer ${
              mode === 'regenerate' ? 'bg-emerald-600/20 border-emerald-400 text-white' : 'bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200'
            }`}
          >
            <div className="font-semibold">🎯 直接改提示词重生成</div>
            <div className="text-[10px] opacity-80 mt-0.5">手动精确编辑生成提示词，原样直跑模型</div>
          </button>
        </div>

        {config.providerOptions && (
          <div>
            <label className="block text-slate-400 mb-1">可选：顺手切换生成方案</label>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
            >
              {Object.entries(config.providerOptions).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </select>
          </div>
        )}

        {/* Mode-specific Body (Completely distinct UX!) */}
        {mode === 'ai_revise' ? (
          <div className="space-y-3">
            <div>
              <label className="block text-indigo-200 font-medium mb-1">你的修订意见（必填 · 告诉 AI 想怎么改）</label>
              <textarea
                rows={4}
                autoFocus
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder={
                  config.placeholder ||
                  '例如：节奏再紧凑一点，高潮笑声更夸张，或者把第 2 镜背景改成赛博霓虹夜市…'
                }
                className="w-full bg-slate-900 border border-indigo-500/40 rounded-lg px-3 py-2 text-slate-100 leading-relaxed"
              />
            </div>

            {config.currentPrompt && (
              <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-2.5 space-y-1.5">
                <button
                  type="button"
                  onClick={() => setShowRefPrompt((v) => !v)}
                  className="w-full flex items-center justify-between text-[11px] text-slate-400 hover:text-slate-200 cursor-pointer"
                >
                  <span>对照查看当前原始内容 / 提示词（只读）</span>
                  <span>{showRefPrompt ? '▲ 收起' : '▼ 展开'}</span>
                </button>
                {showRefPrompt && (
                  <div className="text-[11px] text-slate-400 font-mono bg-slate-950 rounded-lg p-2 max-h-28 overflow-y-auto whitespace-pre-wrap">
                    {config.currentPrompt}
                  </div>
                )}
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <div>
              <label className="block text-emerald-300 font-medium mb-1">最终生成提示词（必填 · 将直接用于生图 / 生音 / 生视频）</label>
              <textarea
                rows={5}
                autoFocus
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="在此直接编辑完整生成提示词…"
                className="w-full bg-slate-950 border border-emerald-500/40 rounded-lg px-3 py-2 text-emerald-100 font-mono leading-relaxed"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">修改备注（可选 · 便于在右侧修订记录里快速识别）</label>
              <input
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="例如：把景别改成了特写、提高了语气强度"
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-slate-200"
              />
            </div>
          </div>
        )}

        {config.targetType !== 'script' && (
          <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
            <input type="checkbox" checked={markPending} onChange={(e) => setMarkPending(e.target.checked)} />
            <span>同步将此项标记为「待重生成」状态</span>
          </label>
        )}

        <div className="flex justify-end gap-2 pt-1">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer">
            取消
          </button>
          <button
            type="submit"
            disabled={!canSubmit}
            className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:bg-slate-800 disabled:text-slate-500 text-white font-semibold cursor-pointer"
          >
            {submitting ? '加入中…' : mode === 'ai_revise' ? '提交 AI 修订意见' : '按新提示词加入重生成'}
          </button>
        </div>
      </form>
    </div>
  );
}
