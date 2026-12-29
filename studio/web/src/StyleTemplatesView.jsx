import React, { useState } from 'react';
import SectionHeader from './SectionHeader';
import CommunityTemplatesPanel from './CommunityTemplatesPanel';

function StyleSwatchPreview({ palette = ['#1e293b', '#4f46e5', '#06b6d4'], previewImage = '', name = '' }) {
  const c0 = palette[0] || '#1e293b';
  const c1 = palette[1] || '#4f46e5';
  const c2 = palette[2] || '#06b6d4';
  if (previewImage) {
    return (
      <div className="aspect-video rounded-xl overflow-hidden bg-black relative border border-slate-800 flex items-center justify-center">
        <img src={previewImage} alt={name} className="w-full h-full object-contain" />
      </div>
    );
  }
  return (
    <div
      className="h-24 rounded-xl relative overflow-hidden border border-white/10 flex flex-col justify-between p-3"
      style={{ background: `linear-gradient(135deg, ${c0} 0%, ${c1} 55%, ${c2} 100%)` }}
    >
      <div className="flex items-center gap-1.5">
        {palette.slice(0, 4).map((hex, i) => (
          <span
            key={i}
            className="w-4 h-4 rounded-full border border-white/40 shadow"
            style={{ backgroundColor: hex }}
            title={hex}
          />
        ))}
      </div>
      <div className="text-[11px] font-semibold text-white drop-shadow bg-black/35 backdrop-blur-xs px-2 py-0.5 rounded-md self-start">
        {name}
      </div>
    </div>
  );
}

export default function StyleTemplatesView({
  styleTemplates = { image_styles: [], video_styles: [], quality_presets: [], workflow_templates: [] },
  recipesCount = 0,
  api,
  onReload,
  showToast,
  renderRecipesContent,
}) {
  const [subTab, setSubTab] = useState('video_styles'); // video_styles | workflow_templates | image_styles | recipes
  const [imgCat, setImgCat] = useState('全部');
  const [vidCat, setVidCat] = useState('全部');
  const [wfCat, setWfCat] = useState('全部');
  const [searchText, setSearchText] = useState('');
  const [editorKind, setEditorKind] = useState(''); // '' | 'image_styles' | 'video_styles' | 'workflow_templates'
  const [form, setForm] = useState({});
  const [wfJsonText, setWfJsonText] = useState('');
  const [saving, setSaving] = useState(false);
  const [uploadingMedia, setUploadingMedia] = useState(false);

  const handleUploadExampleMedia = async (file, onUrl) => {
    if (!file) return;
    setUploadingMedia(true);
    try {
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ''));
        reader.onerror = () => reject(new Error('读取文件失败'));
        reader.readAsDataURL(file);
      });
      const res = await api('/api/template-media', {
        method: 'POST',
        body: JSON.stringify({ filename: file.name, data_base64: dataUrl }),
      });
      if (res?.url) {
        onUrl(res.url);
        showToast(`已上传示例媒体：${res.filename}`);
      }
    } catch (err) {
      showToast(`上传失败：${err.message}`);
    } finally {
      setUploadingMedia(false);
    }
  };

  const imageStyles = styleTemplates.image_styles || [];
  const videoStyles = styleTemplates.video_styles || [];
  const qualityPresets = styleTemplates.quality_presets || [];
  const workflowTemplates = styleTemplates.workflow_templates || [];

  const imgCats = ['全部', ...Array.from(new Set(imageStyles.map((x) => x.category || '其他')))];
  const vidCats = ['全部', ...Array.from(new Set(videoStyles.map((x) => x.category || '其他')))];
  const wfCats = ['全部', ...Array.from(new Set(workflowTemplates.map((x) => x.category || '其他')))];

  const q = searchText.trim().toLowerCase();
  const matchQuery = (x) => !q || JSON.stringify(x).toLowerCase().includes(q);
  const filteredImg = (imgCat === '全部' ? imageStyles : imageStyles.filter((x) => (x.category || '其他') === imgCat)).filter(matchQuery);
  const filteredVid = (vidCat === '全部' ? videoStyles : videoStyles.filter((x) => (x.category || '其他') === vidCat)).filter(matchQuery);
  const filteredWf = (wfCat === '全部' ? workflowTemplates : workflowTemplates.filter((x) => (x.category || '其他') === wfCat)).filter(matchQuery);

  const openNewWorkflowTemplate = () => {
    const baseWf = workflowTemplates.find((x) => x.id === 'h3_standard_ref2va')?.workflow_json || {};
    setEditorKind('workflow_templates');
    setForm({
      id: `custom_wf_${Date.now() % 10000}`,
      name: '',
      category: '自定义',
      recommended_quality: 'balanced_cinema',
      description: '',
      prompt_guide_zh: '',
      prompt_guide_en: '',
      example: { preview_url: '', summary_zh: '', sample_prompt_en: '', sample_params: {} },
      params: [{ key: 'sparse_start_percent', label: '稀疏注意力起始比例', type: 'number', default: 0.2, min: 0, max: 1, step: 0.1 }],
    });
    setWfJsonText(JSON.stringify(baseWf, null, 2));
  };

  const openEditWorkflowTemplate = (tpl, asClone = false) => {
    const copy = structuredClone(tpl);
    if (asClone) {
      copy.id = `${copy.id}_custom_${Date.now() % 1000}`;
      copy.name = `${copy.name} (副本)`;
      delete copy.source;
    }
    copy.example = copy.example || { preview_url: '', summary_zh: '', sample_prompt_en: '', sample_params: {} };
    copy.params = copy.params || [];
    setEditorKind('workflow_templates');
    setForm(copy);
    setWfJsonText(JSON.stringify(copy.workflow_json || {}, null, 2));
  };

  const openNewImageStyle = () => {
    setEditorKind('image_styles');
    setForm({
      id: `custom_img_${Date.now() % 10000}`,
      name: '',
      category: '自定义',
      palette: ['#1e293b', '#6366f1', '#22d3ee'],
      preview_image: '',
      style_anchor_zh: '',
      style_anchor_en: '',
      prompt_prefix: '',
      prompt_suffix: '',
      negative_prompt: 'text, watermark, blurry',
      recommended_for: '',
    });
  };

  const openNewVideoStyle = () => {
    setEditorKind('video_styles');
    setForm({
      id: `custom_vid_${Date.now() % 10000}`,
      name: '',
      category: '自定义',
      default_workflow_id: 'h3_standard_ref2va',
      recommended_quality: 'balanced_cinema',
      camera_recipe: '',
      prompt_skeleton_zh: '',
      prompt_skeleton: '',
      tips: '',
    });
  };

  const saveCustom = async (e) => {
    e.preventDefault();
    if (!form.id?.trim() || !form.name?.trim()) {
      showToast('请填写模板 ID 和名称');
      return;
    }
    let payload = { ...form };
    if (editorKind === 'workflow_templates') {
      try {
        const parsed = JSON.parse(wfJsonText || '{}');
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed) || Object.keys(parsed).length === 0) {
          showToast('ComfyUI 节点 JSON 必须是非空对象');
          return;
        }
        payload.workflow_json = parsed;
      } catch (err) {
        showToast(`ComfyUI JSON 格式错误：${err.message}`);
        return;
      }
    }
    setSaving(true);
    try {
      await api(`/api/style-templates/${editorKind}`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      setEditorKind('');
      showToast('已保存模板！');
      onReload?.();
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const [confirmDelete, setConfirmDelete] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const deleteCustom = (kind, id) => {
    setConfirmDelete({ kind, id });
  };

  const executeDeleteCustom = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      await api(`/api/style-templates/${confirmDelete.kind}/${encodeURIComponent(confirmDelete.id)}`, { method: 'DELETE' });
      showToast('已删除自定义模板');
      setConfirmDelete(null);
      onReload?.();
    } catch (err) {
      showToast(`删除失败：${err.message}`);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold text-white">模板与工作流库</h1>
          <p className="text-xs text-slate-400 mt-1">
            统一模板数据库：节点级 ComfyUI 工作流（{workflowTemplates.length} 套，含动态参数 + 提示词 + 示例 + JSON）、生图风格（{imageStyles.length} 套）、单镜拍法（{videoStyles.length} 套）与全片导演配方
          </p>
        </div>
        <div className="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-1 text-xs flex-wrap">
          {[
            { id: 'video_styles', label: `🎬 单镜拍法 (${videoStyles.length})` },
            { id: 'workflow_templates', label: `🧩 节点工作流 (${workflowTemplates.length})` },
            { id: 'image_styles', label: `🎨 生图风格 (${imageStyles.length})` },
            { id: 'quality_presets', label: `☁️ 画质预设 (${qualityPresets.length})` },
            { id: 'recipes', label: `📋 全片导演配方 (${recipesCount})` },
            { id: 'community', label: '🌐 社区灵感库 & 收藏' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setSubTab(t.id)}
              className={`px-3 py-1.5 rounded-lg font-medium transition cursor-pointer ${
                subTab === t.id ? 'bg-indigo-600 text-white shadow' : 'text-slate-400 hover:text-slate-100'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* SUB-TAB 1: SHOT DIRECTING STYLES (auto-linked to reusable ComfyUI workflows) */}
      {subTab === 'community' && (
        <CommunityTemplatesPanel api={api} showToast={showToast} />
      )}

      {subTab === 'video_styles' && (
        <div className="space-y-6">
          <div className="rounded-xl bg-indigo-950/30 border border-indigo-500/30 px-3.5 py-2.5 text-xs text-indigo-200 flex items-center justify-between gap-2 flex-wrap">
            <span>
              🔗 <strong>拍法自动联动底层节点图</strong>：选定任意单镜拍法时，分镜会自动绑定对应的 ComfyUI 节点工作流、动态参数与云端画质；点卡片上的绿色按钮可直接查看或修改对应节点 JSON。
            </span>
            <button
              type="button"
              onClick={() => setSubTab('workflow_templates')}
              className="px-2.5 py-1 rounded-lg bg-emerald-600/80 hover:bg-emerald-500 text-white text-[11px] font-medium cursor-pointer shrink-0"
            >
              管理底层节点工作流 ({workflowTemplates.length}) →
            </button>
          </div>

          <section className="space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-1.5 flex-wrap text-xs">
                {vidCats.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setVidCat(cat)}
                    className={`px-3 py-1 rounded-full border cursor-pointer transition ${
                      vidCat === cat
                        ? 'bg-cyan-600 border-cyan-500 text-white'
                        : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <input
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  placeholder="🔍 搜索单镜拍法（如 武打/变装/对口型/俯拍）…"
                  className="bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-100 w-64"
                />
                <button
                  type="button"
                  onClick={openNewVideoStyle}
                  className="px-3.5 py-1.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-medium cursor-pointer"
                >
                  + 新建单镜拍法
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {filteredVid.map((vs) => {
                const linkedWf = workflowTemplates.find((w) => w.id === (vs.default_workflow_id || 'h3_standard_ref2va'));
                return (
                  <div key={vs.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2.5 text-xs flex flex-col justify-between">
                    <div className="space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <strong className="text-sm text-white block">{vs.name}</strong>
                          <span className="text-[10px] font-mono text-slate-500">{vs.id}</span>
                        </div>
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-800 text-cyan-300 shrink-0">{vs.category}</span>
                      </div>
                      {linkedWf && (
                        <button
                          type="button"
                          onClick={() => openEditWorkflowTemplate(linkedWf, false)}
                          title="点击查看/编辑该拍法联动的 ComfyUI 节点工作流 JSON"
                          className="w-full text-left text-[11px] text-emerald-300 bg-emerald-950/35 hover:bg-emerald-950/60 border border-emerald-500/30 rounded-lg px-2.5 py-1.5 transition cursor-pointer flex items-center justify-between gap-1.5"
                        >
                          <span className="truncate">🧩 联动节点图：{linkedWf.name}</span>
                          <span className="text-[10px] text-emerald-400 shrink-0">查看 JSON →</span>
                        </button>
                      )}
                      <div className="text-[11px] text-indigo-300 bg-indigo-950/35 border border-indigo-500/25 rounded-lg px-2.5 py-1.5">
                        🎥 运镜公式：{vs.camera_recipe}
                      </div>
                      {vs.example?.preview_url && (
                        <div className="aspect-video rounded-xl overflow-hidden bg-black border border-slate-800 flex items-center justify-center">
                          {/\.(mp4|webm|mov)(\?|$)/i.test(vs.example.preview_url) ? (
                            <video src={vs.example.preview_url} controls muted loop className="w-full h-full object-contain" />
                          ) : (
                            <img src={vs.example.preview_url} alt={vs.name} className="w-full h-full object-contain" />
                          )}
                        </div>
                      )}
                      <p className="text-slate-300 leading-relaxed">{vs.prompt_skeleton_zh || vs.prompt_skeleton}</p>
                      {vs.example?.summary_zh && (
                        <div className="rounded-lg bg-cyan-950/25 border border-cyan-500/25 px-2.5 py-1.5 text-[11px] text-cyan-200/90 space-y-0.5">
                          <div><strong>🎬 示例：</strong>{vs.example.summary_zh}</div>
                          {vs.example.sample_prompt_en && <div className="font-mono text-[10px] text-slate-400 line-clamp-2">{vs.example.sample_prompt_en}</div>}
                        </div>
                      )}
                      {vs.tips && <p className="text-[11px] text-slate-400">💡 {vs.tips}</p>}
                    </div>
                    <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2 text-[11px]">
                      <span className="text-slate-400">画质：<code className="text-cyan-300">{vs.recommended_quality || 'balanced_cinema'}</code></span>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => { setEditorKind('video_styles'); setForm(structuredClone(vs)); }}
                          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                        >
                          编辑
                        </button>
                        {vs.source === 'user' && (
                          <button
                            type="button"
                            onClick={() => deleteCustom('video_styles', vs.id)}
                            className="px-2 py-0.5 rounded bg-rose-950/60 text-rose-300 border border-rose-500/30 cursor-pointer"
                          >
                            删
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </div>
      )}

      {/* SUB-TAB 2: COMFYUI NODE WORKFLOW ENGINE LIBRARY & CLOUD QUALITY PRESETS */}
      {subTab === 'workflow_templates' && (
        <div className="space-y-6">
          <section className="space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-1.5 flex-wrap text-xs">
                {wfCats.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setWfCat(cat)}
                    className={`px-3 py-1 rounded-full border cursor-pointer transition ${
                      wfCat === cat
                        ? 'bg-emerald-600 border-emerald-500 text-white'
                        : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <input
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  placeholder="🔍 搜索节点工作流（如 二采/LoRA/RV2V/变装）…"
                  className="bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-100 w-64"
                />
                <button
                  type="button"
                  onClick={openNewWorkflowTemplate}
                  className="px-3.5 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium cursor-pointer"
                >
                  + 新建 / 导入 ComfyUI 节点模板
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {filteredWf.map((wt) => {
                const nodeCount = wt.workflow_json && typeof wt.workflow_json === 'object' ? Object.keys(wt.workflow_json).length : 0;
                const paramsList = wt.params || [];
                const ex = wt.example || {};
                const usedByCount = videoStyles.filter((v) => (v.default_workflow_id || 'h3_standard_ref2va') === wt.id).length;
                return (
                  <div key={wt.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3 text-xs flex flex-col justify-between">
                    <div className="space-y-2.5">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <strong className="text-sm text-white block">{wt.name}</strong>
                          <span className="text-[10px] font-mono text-slate-500">{wt.id} · 被 {usedByCount} 套单镜拍法复用</span>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-950/70 border border-emerald-500/35 text-emerald-300">{wt.category}</span>
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-800 text-cyan-300 font-mono">{nodeCount} 节点</span>
                          {wt.source === 'user' && <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-950/70 text-amber-300 border border-amber-500/35">自定义</span>}
                        </div>
                      </div>

                      {ex.preview_url && (
                        <div className="aspect-video rounded-xl overflow-hidden bg-black border border-slate-800 flex items-center justify-center">
                          {/\.(mp4|webm|mov)(\?|$)/i.test(ex.preview_url) ? (
                            <video src={ex.preview_url} controls muted loop className="w-full h-full object-contain" />
                          ) : (
                            <img src={ex.preview_url} alt={wt.name} className="w-full h-full object-contain" />
                          )}
                        </div>
                      )}

                      <p className="text-slate-300 leading-relaxed">{wt.description}</p>

                      {wt.prompt_guide_zh && (
                        <div className="rounded-lg bg-slate-900/80 border border-slate-800 px-2.5 py-1.5 text-[11px] text-slate-300">
                          <span className="text-indigo-300 font-medium">✍️ 配套提示词指南：</span>{wt.prompt_guide_zh}
                        </div>
                      )}

                      {ex.summary_zh && (
                        <div className="rounded-lg bg-cyan-950/25 border border-cyan-500/25 px-2.5 py-1.5 text-[11px] text-cyan-200/90 space-y-1">
                          <div><strong>🎬 模板示例：</strong>{ex.summary_zh}</div>
                          {ex.sample_prompt_en && <div className="font-mono text-[10px] text-slate-400 line-clamp-2">{ex.sample_prompt_en}</div>}
                        </div>
                      )}

                      {paramsList.length > 0 && (
                        <div className="flex items-center gap-1.5 flex-wrap pt-0.5">
                          <span className="text-[10px] text-slate-500">动态参数：</span>
                          {paramsList.map((p) => (
                            <span key={p.key} className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-amber-300" title={p.label}>
                              {`{{${p.key}}}`}={String(p.default ?? '')}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2 text-[11px]">
                      <span className="text-slate-400">推荐画质：<code className="text-cyan-300">{wt.recommended_quality || 'balanced_cinema'}</code></span>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => openEditWorkflowTemplate(wt, false)}
                          className="px-2.5 py-1 rounded bg-indigo-600/80 hover:bg-indigo-500 text-white cursor-pointer"
                        >
                          查看 / 编辑 JSON
                        </button>
                        <button
                          type="button"
                          onClick={() => openEditWorkflowTemplate(wt, true)}
                          className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                        >
                          复制
                        </button>
                        {wt.source === 'user' && (
                          <button
                            type="button"
                            onClick={() => deleteCustom('workflow_templates', wt.id)}
                            className="px-2 py-1 rounded bg-rose-950/60 text-rose-300 border border-rose-500/30 cursor-pointer"
                          >
                            删
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </div>
      )}

      {/* SUB-TAB: IMAGE STYLE TEMPLATES */}
      {subTab === 'image_styles' && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-1.5 flex-wrap text-xs">
              {imgCats.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setImgCat(cat)}
                  className={`px-3 py-1 rounded-full border cursor-pointer transition ${
                    imgCat === cat
                      ? 'bg-indigo-600 border-indigo-500 text-white'
                      : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <input
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="🔍 搜索画风关键词（如 胶片/动漫/水墨/赛博）…"
                className="bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-100 w-60"
              />
              <button
                type="button"
                onClick={openNewImageStyle}
                className="px-3.5 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer"
              >
                + 新建生图风格
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {filteredImg.map((st) => (
              <div key={st.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3 flex flex-col justify-between">
                <div className="space-y-2.5">
                  <StyleSwatchPreview palette={st.palette} previewImage={st.example?.preview_url || st.preview_image} name={st.name} />
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-indigo-300">{st.category}</span>
                    <span className="text-[10px] font-mono text-slate-500">{st.id}</span>
                  </div>
                  <p className="text-xs text-slate-200 leading-relaxed">{st.style_anchor_zh || st.style_anchor_en || '自由发挥'}</p>
                  {st.example?.summary_zh && (
                    <div className="rounded-lg bg-cyan-950/25 border border-cyan-500/25 px-2.5 py-1.5 text-[11px] text-cyan-200/90 space-y-0.5">
                      <div><strong>🖼️ 示例：</strong>{st.example.summary_zh}</div>
                      {st.example.sample_prompt_en && <div className="font-mono text-[10px] text-slate-400 line-clamp-2">{st.example.sample_prompt_en}</div>}
                    </div>
                  )}
                </div>
                <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-slate-400 truncate">适用：{st.recommended_for || '通用'}</span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => { setEditorKind('image_styles'); setForm(structuredClone(st)); }}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                    >
                      编辑
                    </button>
                    {st.source === 'user' && (
                      <button
                        type="button"
                        onClick={() => deleteCustom('image_styles', st.id)}
                        className="px-2 py-0.5 rounded bg-rose-950/60 text-rose-300 border border-rose-500/30 cursor-pointer"
                      >
                        删
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* SUB-TAB: CLOUD QUALITY & SAMPLING PRESETS */}
      {subTab === 'quality_presets' && (
        <div className="space-y-4">
          <div className="rounded-xl bg-indigo-950/30 border border-indigo-500/30 px-3.5 py-2.5 text-xs text-indigo-200">
            ☁️ <strong>云端 MiniMax-H3 画质与采样预设</strong>：类似“省电 / 均衡 / 高清”算力档位——文戏开稀疏注意力省 CU，高速打戏与一镜到底关闭稀疏注意力 + <code className="text-cyan-300">er_sde</code> 防糊手残影。可在作品全局设定默认档位，并按单镜单独覆写。
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {qualityPresets.map((qp) => (
              <div key={qp.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2.5 text-xs">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <strong className="text-sm text-white block">{qp.name}</strong>
                    <span className="text-[10px] font-mono text-slate-500">{qp.id}</span>
                  </div>
                  <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-indigo-950/70 border border-indigo-500/35 text-indigo-200 shrink-0">
                    ~{qp.est_cu_per_shot} CU/镜
                  </span>
                </div>
                <p className="text-slate-400 leading-relaxed">{qp.description}</p>
                <div className="flex items-center gap-1.5 flex-wrap pt-1 text-[11px] font-mono text-cyan-300">
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700">{qp.steps} steps</span>
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700">{qp.sampler_name}</span>
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700">{qp.megapixels} MP</span>
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700">
                    {qp.use_sparse_attn ? `稀疏 start=${qp.sparse_start_percent}` : '全密集注意力 (关稀疏)'}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* SUB-TAB: FULL-FILM RECIPES */}
      {subTab === 'recipes' && renderRecipesContent?.()}

      {/* CUSTOM STYLE EDITOR MODAL */}
      {editorKind && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" onClick={() => setEditorKind('')}>
          <form
            onSubmit={saveCustom}
            onClick={(e) => e.stopPropagation()}
            className={`w-full ${editorKind === 'workflow_templates' ? 'max-w-3xl' : 'max-w-xl'} rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-3 text-xs max-h-[88vh] overflow-y-auto`}
          >
            <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
              <h2 className="text-base font-bold text-white">
                {editorKind === 'image_styles'
                  ? '🎨 编辑 / 新建生图风格模板'
                  : editorKind === 'workflow_templates'
                    ? '🧩 编辑 / 导入 ComfyUI 节点工作流模板'
                    : '🎬 编辑 / 新建生视频单镜模板'}
              </h2>
              <button type="button" onClick={() => setEditorKind('')} className="px-2 py-1 rounded bg-slate-800 text-slate-300 cursor-pointer">✕</button>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-400 mb-1">模板 ID（英文）</label>
                <input value={form.id || ''} onChange={(e) => setForm({ ...form, id: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100" />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">显示名称</label>
                <input value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
              </div>
            </div>
            {editorKind === 'workflow_templates' ? (
              <>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">分类</label>
                    <input value={form.category || ''} onChange={(e) => setForm({ ...form, category: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">推荐云端画质档位</label>
                    <select value={form.recommended_quality || 'balanced_cinema'} onChange={(e) => setForm({ ...form, recommended_quality: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100">
                      {qualityPresets.map((qp) => <option key={qp.id} value={qp.id}>{qp.name}</option>)}
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">模板简介</label>
                  <textarea rows={2} value={form.description || ''} onChange={(e) => setForm({ ...form, description: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">配套中文提示词指南</label>
                    <textarea rows={2} value={form.prompt_guide_zh || ''} onChange={(e) => setForm({ ...form, prompt_guide_zh: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">配套英文提示词模板</label>
                    <textarea rows={2} value={form.prompt_guide_en || ''} onChange={(e) => setForm({ ...form, prompt_guide_en: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100" />
                  </div>
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-2">
                  <div className="text-cyan-300 font-medium">🎬 模板示例（展示效果 + 样片链接 + 参考提示词）</div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                    <input
                      value={form.example?.summary_zh || ''}
                      onChange={(e) => setForm({ ...form, example: { ...(form.example || {}), summary_zh: e.target.value } })}
                      placeholder="示例中文效果说明…"
                      className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                    />
                    <div className="flex items-center gap-1.5">
                      <input
                        value={form.example?.preview_url || ''}
                        onChange={(e) => setForm({ ...form, example: { ...(form.example || {}), preview_url: e.target.value } })}
                        placeholder="示例图片/MP4 URL（可选）"
                        className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                      />
                      <label className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-cyan-300 cursor-pointer shrink-0">
                        {uploadingMedia ? '上传中…' : '📤 上传'}
                        <input
                          type="file"
                          accept="image/*,video/mp4,video/webm"
                          className="hidden"
                          onChange={(e) => handleUploadExampleMedia(e.target.files?.[0], (url) => setForm((prev) => ({ ...prev, example: { ...(prev.example || {}), preview_url: url } })))}
                        />
                      </label>
                    </div>
                  </div>
                  <textarea
                    rows={2}
                    value={form.example?.sample_prompt_en || ''}
                    onChange={(e) => setForm({ ...form, example: { ...(form.example || {}), sample_prompt_en: e.target.value } })}
                    placeholder="示例英文提示词…"
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                  />
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-amber-300 font-medium">🎛️ 动态参数定义（在下方 JSON 中用 {'{{key}}'} 引用）</span>
                    <button
                      type="button"
                      onClick={() => setForm({ ...form, params: [...(form.params || []), { key: `param_${(form.params || []).length + 1}`, label: '新参数', type: 'number', default: 1.0 }] })}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-amber-200 cursor-pointer"
                    >
                      + 添加参数
                    </button>
                  </div>
                  {(form.params || []).map((p, pidx) => (
                    <div key={pidx} className="grid grid-cols-12 gap-1.5 items-center">
                      <input
                        value={p.key || ''}
                        onChange={(e) => {
                          const next = [...(form.params || [])];
                          next[pidx] = { ...next[pidx], key: e.target.value };
                          setForm({ ...form, params: next });
                        }}
                        placeholder="key"
                        className="col-span-3 bg-slate-900 border border-slate-700 rounded px-2 py-1 font-mono text-amber-200"
                      />
                      <input
                        value={p.label || ''}
                        onChange={(e) => {
                          const next = [...(form.params || [])];
                          next[pidx] = { ...next[pidx], label: e.target.value };
                          setForm({ ...form, params: next });
                        }}
                        placeholder="中文说明"
                        className="col-span-4 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-slate-100"
                      />
                      <select
                        value={p.type || 'number'}
                        onChange={(e) => {
                          const next = [...(form.params || [])];
                          next[pidx] = { ...next[pidx], type: e.target.value };
                          setForm({ ...form, params: next });
                        }}
                        className="col-span-2 bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-slate-100"
                      >
                        <option value="number">数字</option>
                        <option value="text">文本</option>
                        <option value="select">选项</option>
                      </select>
                      <input
                        value={p.default ?? ''}
                        onChange={(e) => {
                          const next = [...(form.params || [])];
                          const rawVal = e.target.value;
                          next[pidx] = { ...next[pidx], default: p.type === 'number' && rawVal !== '' && !Number.isNaN(Number(rawVal)) ? Number(rawVal) : rawVal };
                          setForm({ ...form, params: next });
                        }}
                        placeholder="默认值"
                        className="col-span-2 bg-slate-900 border border-slate-700 rounded px-2 py-1 font-mono text-slate-100"
                      />
                      <button
                        type="button"
                        onClick={() => setForm({ ...form, params: (form.params || []).filter((_, i) => i !== pidx) })}
                        className="col-span-1 px-1.5 py-1 rounded bg-rose-950/60 text-rose-300 cursor-pointer"
                      >
                        删
                      </button>
                    </div>
                  ))}
                  <div className="text-[10px] text-slate-500">
                    内置自动注入变量：<code>{'{{PROMPT}}'}</code> <code>{'{{PRIMARY_IMAGE}}'}</code> <code>{'{{LAST_FRAME}}'}</code> <code>{'{{DRIVE_VIDEO}}'}</code> <code>{'{{AUDIO_GUIDE}}'}</code> <code>{'{{SECONDS}}'}</code> <code>{'{{SEED}}'}</code> <code>{'{{STEPS}}'}</code> <code>{'{{CFG}}'}</code> <code>{'{{SAMPLER_NAME}}'}</code> <code>{'{{SCHEDULER}}'}</code> <code>{'{{MEGAPIXELS}}'}</code> <code>{'{{FILENAME_PREFIX}}'}</code>
                  </div>
                </div>
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="text-slate-300 font-medium">ComfyUI API Format 节点图 JSON（固定节点 + 动态占位符）</label>
                    <button
                      type="button"
                      onClick={() => {
                        try {
                          setWfJsonText(JSON.stringify(JSON.parse(wfJsonText), null, 2));
                        } catch (err) {
                          showToast(`JSON 格式化失败：${err.message}`);
                        }
                      }}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-cyan-300 text-[11px] cursor-pointer"
                    >
                      ✨ 格式化 JSON
                    </button>
                  </div>
                  <textarea
                    rows={12}
                    value={wfJsonText}
                    onChange={(e) => setWfJsonText(e.target.value)}
                    spellCheck={false}
                    className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 font-mono text-[11px] text-emerald-200 leading-relaxed"
                  />
                </div>
              </>
            ) : editorKind === 'image_styles' ? (
              <>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">分类</label>
                    <input value={form.category || ''} onChange={(e) => setForm({ ...form, category: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">预览样张（URL 或上传本地图片，留空用色卡）</label>
                    <div className="flex items-center gap-1.5">
                      <input
                        value={form.example?.preview_url || form.preview_image || ''}
                        onChange={(e) => setForm({ ...form, preview_image: e.target.value, example: { ...(form.example || {}), preview_url: e.target.value } })}
                        className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                      />
                      <label className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-cyan-300 cursor-pointer shrink-0">
                        {uploadingMedia ? '上传中…' : '📤 上传'}
                        <input
                          type="file"
                          accept="image/*"
                          className="hidden"
                          onChange={(e) => handleUploadExampleMedia(e.target.files?.[0], (url) => setForm((prev) => ({ ...prev, preview_image: url, example: { ...(prev.example || {}), preview_url: url } })))}
                        />
                      </label>
                    </div>
                  </div>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">中文画风锚点描述</label>
                  <textarea rows={2} value={form.style_anchor_zh || ''} onChange={(e) => setForm({ ...form, style_anchor_zh: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">英文画风锚点（喂给生图/视频模型）</label>
                  <textarea rows={3} value={form.style_anchor_en || ''} onChange={(e) => setForm({ ...form, style_anchor_en: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100" />
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-2.5 space-y-1.5">
                  <div className="text-cyan-300 font-medium">🖼️ 示例说明与参考英文 Prompt</div>
                  <input
                    value={form.example?.summary_zh || ''}
                    onChange={(e) => setForm({ ...form, example: { ...(form.example || {}), summary_zh: e.target.value } })}
                    placeholder="中文示例效果说明…"
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  />
                  <textarea
                    rows={2}
                    value={form.example?.sample_prompt_en || ''}
                    onChange={(e) => setForm({ ...form, example: { ...(form.example || {}), sample_prompt_en: e.target.value } })}
                    placeholder="英文示例提示词…"
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">负向避坑词（Negative Prompt）</label>
                  <input value={form.negative_prompt || ''} onChange={(e) => setForm({ ...form, negative_prompt: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200" />
                </div>
              </>
            ) : (
              <>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">分类</label>
                    <input value={form.category || ''} onChange={(e) => setForm({ ...form, category: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                  </div>
                  <div>
                    <label className="block text-emerald-300 mb-1">默认联动 ComfyUI 节点工作流</label>
                    <select value={form.default_workflow_id || 'h3_standard_ref2va'} onChange={(e) => setForm({ ...form, default_workflow_id: e.target.value })} className="w-full bg-slate-900 border border-emerald-500/40 rounded-lg px-2.5 py-1.5 text-slate-100">
                      {workflowTemplates.map((wt) => <option key={wt.id} value={wt.id}>{wt.name}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">推荐云端画质档位</label>
                    <select value={form.recommended_quality || 'balanced_cinema'} onChange={(e) => setForm({ ...form, recommended_quality: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100">
                      {qualityPresets.map((q) => <option key={q.id} value={q.id}>{q.name}</option>)}
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">官方运镜公式（Motion Type + Amplitude + Speed）</label>
                  <input value={form.camera_recipe || ''} onChange={(e) => setForm({ ...form, camera_recipe: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">中文拍法说明</label>
                  <textarea rows={2} value={form.prompt_skeleton_zh || ''} onChange={(e) => setForm({ ...form, prompt_skeleton_zh: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">英文 H3 提示词骨架</label>
                  <textarea rows={3} value={form.prompt_skeleton || ''} onChange={(e) => setForm({ ...form, prompt_skeleton: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100" />
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-2.5 space-y-1.5">
                  <div className="text-cyan-300 font-medium">🎬 单镜示例（上传示例图/MP4 + 说明 + 参考 Prompt）</div>
                  <div className="flex items-center gap-1.5">
                    <input
                      value={form.example?.preview_url || ''}
                      onChange={(e) => setForm({ ...form, example: { ...(form.example || {}), preview_url: e.target.value } })}
                      placeholder="示例图片/MP4 URL（可选）"
                      className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                    />
                    <label className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-cyan-300 cursor-pointer shrink-0">
                      {uploadingMedia ? '上传中…' : '📤 上传'}
                      <input
                        type="file"
                        accept="image/*,video/mp4,video/webm"
                        className="hidden"
                        onChange={(e) => handleUploadExampleMedia(e.target.files?.[0], (url) => setForm((prev) => ({ ...prev, example: { ...(prev.example || {}), preview_url: url } })))}
                      />
                    </label>
                  </div>
                  <input
                    value={form.example?.summary_zh || ''}
                    onChange={(e) => setForm({ ...form, example: { ...(form.example || {}), summary_zh: e.target.value } })}
                    placeholder="中文示例效果说明…"
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  />
                  <textarea
                    rows={2}
                    value={form.example?.sample_prompt_en || ''}
                    onChange={(e) => setForm({ ...form, example: { ...(form.example || {}), sample_prompt_en: e.target.value } })}
                    placeholder="英文示例提示词…"
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                  />
                </div>
              </>
            )}
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
              <button type="button" onClick={() => setEditorKind('')} className="px-3.5 py-1.5 rounded-xl bg-slate-800 text-slate-300 cursor-pointer">取消</button>
              <button type="submit" disabled={saving} className="px-4 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium cursor-pointer disabled:opacity-50">
                {saving ? '保存中…' : '保存模板'}
              </button>
            </div>
          </form>
        </div>
      )}

      {confirmDelete && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4" onClick={() => !deleting && setConfirmDelete(null)}>
          <div className="w-full max-w-md rounded-2xl bg-[#131722] border border-rose-500/40 p-5 space-y-4 shadow-2xl text-xs" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-base font-semibold text-white">确认删除自定义模板？</h3>
            <p className="text-slate-300 leading-relaxed">
              即将从模板库永久删除自定义模板 <code className="text-rose-300">{confirmDelete.id}</code>（类别：{confirmDelete.kind}）。此操作不可撤销。
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" disabled={deleting} onClick={() => setConfirmDelete(null)} className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer">取消</button>
              <button type="button" disabled={deleting} onClick={executeDeleteCustom} className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-medium cursor-pointer disabled:opacity-50">
                {deleting ? '删除中...' : '确认删除'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
