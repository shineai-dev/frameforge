import React from 'react';

export default function SectionHeader({ badge, title, subtitle, actions, tone = 'indigo', className = 'mb-3' }) {
  const badgeTone =
    tone === 'violet'
      ? 'bg-violet-500/15 border-violet-500/40 text-violet-300'
      : tone === 'emerald'
        ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300'
        : 'bg-indigo-500/15 border-indigo-500/35 text-indigo-300';

  return (
    <div className={`flex items-center justify-between gap-3 flex-wrap ${className}`}>
      <div className="flex items-center gap-2.5 flex-wrap min-w-0">
        {badge && (
          <span className={`px-2 py-0.5 rounded-md border font-mono text-[11px] font-semibold tracking-wider shrink-0 ${badgeTone}`}>
            {badge}
          </span>
        )}
        <h2 className="text-sm font-semibold text-white">{title}</h2>
        {subtitle && <span className="text-xs text-slate-400">{subtitle}</span>}
      </div>
      {actions && <div className="flex items-center gap-2 flex-wrap shrink-0">{actions}</div>}
    </div>
  );
}
