import React, { useEffect, useState } from 'react';

export default function RegenerateModal({ config, onClose, onConfirm }) {
  const [mode, setMode] = useState('regenerate'); // 'regenerate' | 'ai_revise'
  const [comment, setComment] = useState('');
  const [prompt, setPrompt] = useState('');
  const [provider, setProvider] = useState('');
  const [markPending, setMarkPending] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!config) return;
    setMode(config.defaultMode || 'regenerate');
    setComment('');
    setPrompt(config.currentPrompt || '');
    setProvider(config.currentProvider || '');
    setMarkPending(config.targetType !== 'script');
  }, [config]);

  if (!config) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!comment.trim() && !prompt.trim()) return;
    setSubmitting(true);
    try {
      await onConfirm({
        target_type: config.targetType,
        target_id: config.targetId,
        target_label: config.targetLabel,
        mode,
        comment: comment.trim(),
        prompt: prompt.trim(),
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

        {/* Mode Switch: AI Revise Opinion vs Direct Prompt Regenerate */}
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => setMode('ai_revise')}
            className={`py-2 px-3 rounded-xl border text-left transition cursor-pointer ${
              mode === 'ai_revise' ? 'bg-indigo-600/25 border-indigo-400 text-white' : 'bg-slate-900 border-slate-700 text-slate-400'
            }`}
          >
            <div className="font-semibold">✨ 提意见让 AI 修订</div>
            <div className="text-[10px] opacity-80 mt-0.5">用大白话说哪里不好，AI 帮你重写提示词并重生成</div>
          </button>
          <button
            type="button"
            onClick={() => setMode('regenerate')}
            className={`py-2 px-3 rounded-xl border text-left transition cursor-pointer ${
              mode === 'regenerate' ? 'bg-indigo-600/25 border-indigo-400 text-white' : 'bg-slate-900 border-slate-700 text-slate-400'
            }`}
          >
            <div className="font-semibold">🎯 直接改提示词重生成</div>
            <div className="text-[10px] opacity-80 mt-0.5">直接修改下方生图/生音/生视频提示词</div>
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

        <div>
          <label className="block text-slate-400 mb-1">修改意见（告诉 AI 要怎么改）</label>
          <textarea
            rows={2}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="例如：语气更暴躁一点 / 画面背景暗一点 / 保持三人同框不要切镜…"
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
          />
        </div>

        <div>
          <label className="block text-slate-400 mb-1">用于生成的提示词（已自动回填当前提示词，可直接微调）</label>
          <textarea
            rows={4}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="留空则由 Agent 根据上方修改意见自动改写提示词"
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-200 font-mono leading-relaxed"
          />
        </div>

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
            disabled={submitting || (!comment.trim() && !prompt.trim())}
            className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:bg-slate-800 disabled:text-slate-500 text-white font-semibold cursor-pointer"
          >
            {submitting ? '加入中…' : '加入本轮修订队列'}
          </button>
        </div>
      </form>
    </div>
  );
}
