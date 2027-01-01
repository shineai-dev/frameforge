import React, { useState } from 'react';

const PHASE_LABELS = {
  queued: '排队初始化',
  bgm: 'Stage 1 · BGM/翻唱',
  voices: 'Stage 2 · 角色定音',
  shots: 'Stage 3 · 分镜视频推理',
  enhancing: 'Stage 3+ · 1080p超分/RIFE补帧',
  done: '已完成',
};

function fmtDur(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}h ${m}m ${r}s`;
  if (m > 0) return `${m}m ${r}s`;
  return `${r}s`;
}

export default function GpuTelemetryChart({ telemetry, compact = false }) {
  const [hoverIdx, setHoverIdx] = useState(null);
  const [showStages, setShowStages] = useState(false);

  if (!telemetry || !Array.isArray(telemetry.points) || telemetry.points.length === 0) {
    return (
      <div className={`rounded-2xl bg-[#131722] border border-slate-800 ${compact ? 'p-3' : 'p-4'} text-xs text-slate-400`}>
        <div className="flex items-center justify-between gap-2 mb-1">
          <span className="font-semibold text-slate-200">📊 云端 GPU 与显存监控</span>
          <span className="text-[10px] text-slate-500">5s 采样 · 暂无数据</span>
        </div>
        <p className="text-[11px] text-slate-500 leading-relaxed">
          启动云端渲染后每 5s 记录 GPU 算力与显存曲线，便于排查空转瓶颈。
        </p>
      </div>
    );
  }

  const pts = telemetry.points;
  const maxT = Math.max(1, pts[pts.length - 1]?.t_sec || telemetry.duration_sec || 1);
  const W = compact ? 320 : 760;
  const H = compact ? 130 : 190;
  const padL = compact ? 30 : 38;
  const padR = 10;
  const padT = 10;
  const padB = 22;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const xOf = (t) => padL + (t / maxT) * plotW;
  const yOf = (pct) => padT + (1 - Math.max(0, Math.min(100, pct)) / 100) * plotH;

  const gpuPath = pts
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${xOf(p.t_sec).toFixed(1)},${yOf(p.gpu_util).toFixed(1)}`)
    .join(' ');
  const vramPath = pts
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${xOf(p.t_sec).toFixed(1)},${yOf(p.vram_pct).toFixed(1)}`)
    .join(' ');
  const gpuArea = `${gpuPath} L${xOf(pts[pts.length - 1].t_sec).toFixed(1)},${(padT + plotH).toFixed(1)} L${xOf(pts[0].t_sec).toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

  const hov = hoverIdx !== null && pts[hoverIdx] ? pts[hoverIdx] : null;
  const vramTotGb = telemetry.vram_total_mb ? (telemetry.vram_total_mb / 1024).toFixed(1) : '—';
  const avgVramGb = (telemetry.avg_vram_mb / 1024).toFixed(1);
  const peakVramGb = (telemetry.peak_vram_mb / 1024).toFixed(1);

  return (
    <div className={`rounded-2xl bg-[#131722] border border-slate-800 ${compact ? 'p-3 space-y-2.5' : 'p-4 space-y-3.5'}`}>
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex items-center gap-1.5">
          <span className={`${compact ? 'text-xs' : 'text-sm'} font-semibold text-white`}>📊 云端 GPU 与显存监控</span>
          <span className="px-1.5 py-0.5 rounded-full bg-slate-800 text-slate-300 text-[10px]">
            {fmtDur(telemetry.duration_sec)}
          </span>
        </div>
        <div className="flex items-center gap-2 text-[10px]">
          <span className="flex items-center gap-1 text-sky-300">
            <span className="inline-block w-2 h-0.5 bg-sky-400 rounded" /> GPU
          </span>
          <span className="flex items-center gap-1 text-violet-300">
            <span className="inline-block w-2 h-0.5 bg-violet-400 rounded" /> 显存
          </span>
        </div>
      </div>

      {/* KPI Row */}
      <div className={`grid ${compact ? 'grid-cols-2 gap-1.5' : 'grid-cols-2 sm:grid-cols-4 gap-2.5'} text-xs`}>
        <div className={`rounded-xl bg-slate-900/80 border border-slate-800 ${compact ? 'p-2' : 'p-2.5'}`}>
          <div className="text-[10px] text-slate-400">平均 GPU</div>
          <div className={`${compact ? 'text-sm' : 'text-lg'} font-bold mt-0.5 ${telemetry.avg_gpu_util >= 70 ? 'text-emerald-300' : telemetry.avg_gpu_util >= 40 ? 'text-amber-300' : 'text-rose-400'}`}>
            {telemetry.avg_gpu_util}%
          </div>
          <div className="text-[10px] text-slate-500">峰 {telemetry.max_gpu_util}%</div>
        </div>
        <div className={`rounded-xl bg-slate-900/80 border border-slate-800 ${compact ? 'p-2' : 'p-2.5'}`}>
          <div className="text-[10px] text-slate-400">均 / 峰显存</div>
          <div className={`${compact ? 'text-sm' : 'text-lg'} font-bold text-violet-300 mt-0.5`}>
            {avgVramGb}/{peakVramGb}G
          </div>
          <div className="text-[10px] text-slate-500">总 {vramTotGb}G ({telemetry.avg_vram_pct}%)</div>
        </div>
        <div className={`rounded-xl bg-slate-900/80 border border-slate-800 ${compact ? 'p-2' : 'p-2.5'}`}>
          <div className="text-[10px] text-slate-400">空转 (&lt;10%)</div>
          <div className={`${compact ? 'text-sm' : 'text-lg'} font-bold mt-0.5 ${telemetry.idle_pct >= 30 ? 'text-rose-400' : telemetry.idle_pct >= 15 ? 'text-amber-300' : 'text-emerald-300'}`}>
            {telemetry.idle_pct}%
          </div>
          <div className="text-[10px] text-slate-500">约 {fmtDur(telemetry.idle_sec)}</div>
        </div>
        <div className={`rounded-xl bg-slate-900/80 border border-slate-800 ${compact ? 'p-2' : 'p-2.5'}`}>
          <div className="text-[10px] text-slate-400">采样点 / 阶段</div>
          <div className={`${compact ? 'text-sm' : 'text-lg'} font-bold text-sky-300 mt-0.5`}>{telemetry.sample_count} 点</div>
          <div className="text-[10px] text-slate-500">{(telemetry.by_stage || []).length} 阶段 · 5s</div>
        </div>
      </div>

      {/* Native SVG Dual-Line Chart */}
      <div className="relative rounded-xl bg-slate-950/80 border border-slate-800/80 p-1.5 overflow-x-auto">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className={`w-full ${compact ? 'h-28' : 'h-44'} select-none`}
          onMouseLeave={() => setHoverIdx(null)}
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const relX = ((e.clientX - rect.left) / rect.width) * W;
            const frac = Math.max(0, Math.min(1, (relX - padL) / plotW));
            const targetT = frac * maxT;
            let best = 0;
            let bestDist = Infinity;
            for (let i = 0; i < pts.length; i += 1) {
              const d = Math.abs(pts[i].t_sec - targetT);
              if (d < bestDist) {
                bestDist = d;
                best = i;
              }
            }
            setHoverIdx(best);
          }}
        >
          {/* Horizontal grid lines */}
          {[0, 25, 50, 75, 100].map((v) => (
            <g key={v}>
              <line x1={padL} y1={yOf(v)} x2={W - padR} y2={yOf(v)} stroke="#1e293b" strokeDasharray={v === 0 ? '' : '3 3'} />
              <text x={padL - 6} y={yOf(v) + 3} textAnchor="end" fontSize="9" fill="#64748b">
                {v}%
              </text>
            </g>
          ))}
          {/* X axis labels */}
          {[0, 0.25, 0.5, 0.75, 1].map((f) => {
            const t = maxT * f;
            return (
              <text key={f} x={xOf(t)} y={H - 6} textAnchor="middle" fontSize="9" fill="#64748b">
                {fmtDur(t)}
              </text>
            );
          })}

          {/* Idle warning band (<10%) */}
          <rect x={padL} y={yOf(10)} width={plotW} height={yOf(0) - yOf(10)} fill="rgba(244,63,94,0.06)" />

          {/* GPU area + line */}
          <path d={gpuArea} fill="rgba(56,189,248,0.12)" />
          <path d={gpuPath} fill="none" stroke="#38bdf8" strokeWidth="1.8" strokeLinejoin="round" />

          {/* VRAM line */}
          <path d={vramPath} fill="none" stroke="#a78bfa" strokeWidth="1.6" strokeDasharray="4 2" strokeLinejoin="round" />

          {/* Hover cursor */}
          {hov && (
            <g>
              <line x1={xOf(hov.t_sec)} y1={padT} x2={xOf(hov.t_sec)} y2={padT + plotH} stroke="#94a3b8" strokeDasharray="2 2" />
              <circle cx={xOf(hov.t_sec)} cy={yOf(hov.gpu_util)} r="3.5" fill="#38bdf8" stroke="#0f172a" strokeWidth="1.5" />
              <circle cx={xOf(hov.t_sec)} cy={yOf(hov.vram_pct)} r="3.5" fill="#a78bfa" stroke="#0f172a" strokeWidth="1.5" />
            </g>
          )}
        </svg>

        {hov && (
          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-slate-200">
            <span>⏱️ {fmtDur(hov.t_sec)}</span>
            <span className="text-sky-300">GPU: <strong>{hov.gpu_util}%</strong></span>
            <span className="text-violet-300">
              显存: <strong>{(hov.vram_used_mb / 1024).toFixed(1)} GB ({hov.vram_pct}%)</strong>
            </span>
            <span className="text-slate-400">
              阶段: {PHASE_LABELS[hov.phase] || hov.phase || '—'}{hov.active_item ? ` · ${hov.active_item}` : ''}
            </span>
          </div>
        )}
      </div>

      {/* Per-Stage Breakdown Table */}
      {(telemetry.by_stage || []).length > 0 && (
        compact ? (
          <div>
            <button
              type="button"
              onClick={() => setShowStages((v) => !v)}
              className="w-full flex items-center justify-between text-[11px] text-slate-400 hover:text-slate-200 cursor-pointer"
            >
              <span>分阶段 GPU 耗时拆解（{telemetry.by_stage.length}）</span>
              <span>{showStages ? '▲' : '▼'}</span>
            </button>
            {showStages && (
              <div className="mt-1.5 space-y-1.5 text-[10px]">
                {telemetry.by_stage.map((st) => (
                  <div key={st.phase} className="rounded-lg bg-slate-900/70 border border-slate-800 px-2 py-1.5 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-slate-200 font-medium truncate">{PHASE_LABELS[st.phase] || st.phase}</div>
                      <div className="text-slate-500">{fmtDur(st.duration_sec)} · {(st.avg_vram_mb / 1024).toFixed(1)}G</div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className={`font-bold ${st.avg_gpu_util >= 70 ? 'text-emerald-300' : st.avg_gpu_util >= 35 ? 'text-amber-300' : 'text-rose-400'}`}>
                        {st.avg_gpu_util}%
                      </div>
                      <div className="text-slate-500">空转 {st.idle_pct}%</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 text-[11px]">
            {telemetry.by_stage.map((st) => (
              <div key={st.phase} className="rounded-lg bg-slate-900/70 border border-slate-800 px-2.5 py-2 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-slate-200 font-medium truncate">{PHASE_LABELS[st.phase] || st.phase}</div>
                  <div className="text-[10px] text-slate-500">
                    耗时 {fmtDur(st.duration_sec)} · 均显存 {(st.avg_vram_mb / 1024).toFixed(1)} GB
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <div className={`font-bold ${st.avg_gpu_util >= 70 ? 'text-emerald-300' : st.avg_gpu_util >= 35 ? 'text-amber-300' : 'text-rose-400'}`}>
                    GPU {st.avg_gpu_util}%
                  </div>
                  <div className="text-[10px] text-slate-500">空转 {st.idle_pct}%</div>
                </div>
              </div>
            ))}
          </div>
        )
      )}
    </div>
  );
}
