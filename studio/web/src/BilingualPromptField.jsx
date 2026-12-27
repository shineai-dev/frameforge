import React, { useEffect, useRef, useState } from 'react';

/**
 * Compact, reusable bilingual prompt editor for all FrameForge prompt fields
 * (style anchor, cast, variations, scenes, props, BGM, keyframes, shot video prompts).
 *
 * - Default view shows ONLY a single compact textarea (Chinese by default) so pages never bloat.
 * - Inline pill switcher toggles [中文] / [英文] in-place, plus [双语对比] side-by-side modal.
 * - Editing Chinese reveals a compact 1-line bar to submit (origZh + editedZh + currentEn)
 *   directly into the Agent revision queue.
 */
export default function BilingualPromptField({
  label,
  enValue = '',
  zhValue = '',
  onChangeEn,
  onChangeZh,
  rows = 3,
  placeholderZh = '输入或修改中文提示词（改完可直接提交给 Agent 同步改写英文模型提示词）',
  placeholderEn = 'English model prompt (e.g. MiniMax-H3 format)',
  onSubmitZhRevision,
  onOpenHistory,
}) {
  const [langTab, setLangTab] = useState(() => (zhValue || !enValue ? 'zh' : 'en'));
  const [compareOpen, setCompareOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const baselineZhRef = useRef(zhValue || '');

  // Keep baseline synced when external reload replaces zhValue while clean
  useEffect(() => {
    if (!zhValue && baselineZhRef.current === '') return;
    if (zhValue === baselineZhRef.current) return;
  }, [zhValue]);

  const zhDirty = (zhValue || '') !== (baselineZhRef.current || '') && (zhValue || '').trim().length > 0;

  const handleSubmitRevision = async () => {
    if (!onSubmitZhRevision || !zhDirty) return;
    setSubmitting(true);
    try {
      await onSubmitZhRevision({
        origZh: baselineZhRef.current || '',
        editedZh: zhValue || '',
        currentEn: enValue || '',
      });
      baselineZhRef.current = zhValue || '';
    } finally {
      setSubmitting(false);
    }
  };

  const handleRevertZh = () => {
    onChangeZh?.(baselineZhRef.current || '');
  };

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <label className="text-slate-400 text-xs">{label}</label>
        <div className="flex items-center gap-1 text-[11px]">
          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-700/80 p-0.5">
            <button
              type="button"
              onClick={() => setLangTab('zh')}
              className={`px-2 py-0.5 rounded-md cursor-pointer transition ${
                langTab === 'zh' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              中文
            </button>
            <button
              type="button"
              onClick={() => setLangTab('en')}
              className={`px-2 py-0.5 rounded-md cursor-pointer transition ${
                langTab === 'en' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              英文原版
            </button>
          </div>
          <button
            type="button"
            onClick={() => setCompareOpen(true)}
            title="打开左右双语对照弹窗"
            className="px-2 py-0.5 rounded-md bg-slate-900 hover:bg-slate-800 text-slate-300 border border-slate-700/80 cursor-pointer"
          >
            双语对比
          </button>
          {onOpenHistory && (
            <button
              type="button"
              onClick={onOpenHistory}
              title="查看历史版本并一键回退"
              className="px-2 py-0.5 rounded-md bg-slate-900 hover:bg-slate-800 text-slate-300 border border-slate-700/80 cursor-pointer"
            >
              🕓 历史
            </button>
          )}
        </div>
      </div>

      {langTab === 'zh' ? (
        <div className="space-y-1.5">
          {!zhValue && enValue && (
            <div className="text-[11px] text-amber-300/90 bg-amber-950/25 border border-amber-500/25 rounded-lg px-2.5 py-1 flex items-center justify-between gap-2">
              <span>此项暂未附带中文翻译，可点右上角「英文原版」查看，或直接在此输入你的中文修改意图提交给 Agent。</span>
              <button
                type="button"
                onClick={() => setLangTab('en')}
                className="shrink-0 underline text-amber-200 cursor-pointer"
              >
                看英文
              </button>
            </div>
          )}
          <textarea
            rows={rows}
            value={zhValue || ''}
            onChange={(e) => onChangeZh?.(e.target.value)}
            placeholder={placeholderZh}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 leading-relaxed"
          />
          {zhDirty && onSubmitZhRevision && (
            <div className="flex items-center justify-between gap-2 flex-wrap text-[11px] bg-indigo-950/40 border border-indigo-500/35 rounded-lg px-2.5 py-1.5">
              <span className="text-indigo-200">已修改中文内容，可直接提交给 Agent 同步改写英文模型提示词：</span>
              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleSubmitRevision}
                  className="px-2.5 py-0.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium cursor-pointer disabled:opacity-50"
                >
                  {submitting ? '提交中…' : '✨ 提交中文修订给 Agent'}
                </button>
                <button
                  type="button"
                  onClick={handleRevertZh}
                  className="px-2 py-0.5 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
                >
                  还原
                </button>
              </div>
            </div>
          )}
        </div>
      ) : (
        <textarea
          rows={rows}
          value={enValue || ''}
          onChange={(e) => onChangeEn?.(e.target.value)}
          placeholder={placeholderEn}
          className="w-full bg-[#090b10] border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-200 leading-relaxed"
        />
      )}

      {compareOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setCompareOpen(false)}
        >
          <div
            className="w-full max-w-4xl rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-white">双语提示词对照 · {label}</h3>
                <p className="text-xs text-slate-400 mt-0.5">左侧改中文后可一键提交给 Agent，自动同步编译为右侧合规的模型英文格式</p>
              </div>
              <button
                type="button"
                onClick={() => setCompareOpen(false)}
                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
              >
                关闭
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="space-y-1.5">
                <div className="text-indigo-300 font-medium">中文可读版（可直接编辑修订）</div>
                <textarea
                  rows={12}
                  value={zhValue || ''}
                  onChange={(e) => onChangeZh?.(e.target.value)}
                  placeholder={placeholderZh}
                  className="w-full bg-slate-900 border border-slate-700 rounded-xl p-3 text-slate-100 leading-relaxed"
                />
              </div>
              <div className="space-y-1.5">
                <div className="text-emerald-300 font-medium">英文模型原版（MiniMax-H3 / 生图格式）</div>
                <textarea
                  rows={12}
                  value={enValue || ''}
                  onChange={(e) => onChangeEn?.(e.target.value)}
                  placeholder={placeholderEn}
                  className="w-full bg-[#090b10] border border-slate-700 rounded-xl p-3 font-mono text-slate-200 leading-relaxed"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-2">
              {zhDirty && onSubmitZhRevision && (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={async () => {
                    await handleSubmitRevision();
                    setCompareOpen(false);
                  }}
                  className="px-4 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white cursor-pointer disabled:opacity-50"
                >
                  ✨ 提交中文修订给 Agent
                </button>
              )}
              <button
                type="button"
                onClick={() => setCompareOpen(false)}
                className="px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
              >
                完成
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
