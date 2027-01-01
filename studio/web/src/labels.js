// Human-friendly Chinese labels for all FrameForge Studio schema enums & statuses

export const RESOLUTION_PRESETS = [
  { id: '9:16', label: '9:16 竖屏高清 (720×1280)', width: 720, height: 1280 },
  { id: '16:9', label: '16:9 横屏高清 (1280×720)', width: 1280, height: 720 },
  { id: '1:1', label: '1:1 方形画幅 (768×768)', width: 768, height: 768 },
  { id: '16:9-fhd', label: '16:9 1080P (1920×1080)', width: 1920, height: 1080 },
  { id: '9:16-fhd', label: '9:16 1080P (1080×1920)', width: 1080, height: 1920 },
];

export const AUDIO_MODE_LABELS = {
  native_h3: '视频模型原生配音 + 音效',
  local_tts: '本地零算力配音 (TTS)',
  source_audio: '保留参考片原音轨 + 混入音效',
};

export const SUBTITLE_MODE_LABELS = {
  bilingual: '中英双语硬字幕',
  single: '单语硬字幕',
  none: '无字幕',
};

export const SUBTITLE_ALIGN_LABELS = {
  whisper: '本地 Whisper 毫秒级语音对齐',
  script: '按剧本分镜时间轴',
};

export const IMAGE_PROVIDER_LABELS = {
  agent_image: '当前 Agent 生图',
  colab_image: '云端 Colab 生图',
  local_file: '使用本地图片文件',
  none: '不生成图片',
};

export const KEYFRAME_START_MODE_LABELS = {
  ai_generate: '✨ AI 生成首帧（推荐）',
  prev_tail: '🔗 用上一镜视频真实尾帧',
  local_file: '📁 指定本地图片文件',
  none: '无首帧（视频驱动模式）',
};

export const KEYFRAME_END_MODE_LABELS = {
  none: '留空（AI 自由发挥收尾 · 默认）',
  ai_generate: '✨ AI 生成独立尾帧',
  next_start: '🔗 复用下一镜首帧作尾帧（0 额外生图）',
  local_file: '📁 指定本地尾帧图片',
};

export const AUDIO_GUIDE_MODE_LABELS = {
  none: '不启用音频驱动（默认）',
  slice_vocals: '🎤 对口型演唱（自动切分，优先人声干声）',
  slice_source_audio: '🥁 动作/舞蹈卡点（自动切分，跟随原曲节拍）',
  local_file: '📁 指定本镜本地音频文件',
};

export const AUDIO_GUIDE_INTENT_LABELS = {
  none: '关闭（画面自由发挥）',
  lip_sync: '🎤 对口型演唱（优先用人声干声）',
  beat_sync: '🥁 动作 / 舞蹈卡点（跟随原曲节拍）',
};

export const AUDIO_GUIDE_SOURCE_LABELS = {
  none: '无',
  global_slice: '引用全局音轨切片（按本镜时长自动切分）',
  local_file: '直接指定本镜本地音频文件',
};

export const CAST_SHEET_MODE_LABELS = {
  deluxe: '💎 豪华多格角色设定卡（6角度+特写+表情+色卡+光影，推荐）',
  standard: '标准纯净三视图 / 主图（直接锁脸）',
};

export const TIME_OF_DAY_OPTIONS = [
  '凌晨', '早晨', '上午', '中午', '下午', '黄昏', '夜晚', '深夜', '子夜',
];

export const VOICE_PROVIDER_LABELS = {
  bootstrap_first: '云端开机棚录自动锁音',
  agent_audio: '借用当前 Agent 音频工具',
  local_tts: '本地 TTS 预生成试听',
  local_file: '使用本地音色文件',
  none: '不锁定角色音色',
};

export const BGM_PROVIDER_LABELS = {
  none: '无配乐（仅人声与音效）',
  colab_acemusic_flash: '云端 ACE-Music-V1-Flash 定制配乐（新一代 48kHz）',
  colab_acestep: '云端 ACE-Step 1.5 定制配乐（经典稳定版）',
  local_catalog: '本地免版权曲库自动匹配',
  agent_audio: '借用当前 Agent 音频工具',
  local_file: '使用本地音频文件',
};

export const VIDEO_PROVIDER_LABELS = {
  colab_h3: 'Colab L4 云端渲染 (MiniMax-H3)',
  colab_tela: 'Colab 云端渲染 (Tela)',
  agent_video: '借用当前 Agent 视频工具',
  local_clip: '使用本地现有视频片段',
  image_kenburns: '静态图推拉运镜',
  hyperframes: '代码渲染动画 (HyperFrames)',
  remotion: '代码标注合成 (Remotion)',
  blender_3d: 'Blender 3D 渲染',
};

export const H3_MODE_LABELS = {
  ref2va: '首帧 + 角色/声纹锁（可叠尾帧锁）',
  fl2va: '原生首尾帧音画同出 (FL2VA)',
  motion_extend: '接力上一镜尾帧连续演',
  video_drive: '参考视频锁动作重制',
};

export const TRANSITION_LABELS = {
  cut: '硬切',
  crossfade: '柔和叠化',
  dissolve: '淡入叠化',
  fade_black: '黑场过渡',
  flash_white: '闪白冲击',
  l_cut: 'L-Cut 尾音缓冲',
  continue: '连续接力',
};

export const TRANSITION_ICONS = {
  cut: '|',
  crossfade: '◐',
  dissolve: '◐',
  fade_black: '■',
  flash_white: '⚡',
  l_cut: '♪',
  continue: '→',
};

export const PHASE_LABELS = {
  draft: '草稿规划中',
  awaiting_rea_import: '等待 Agent 解析 rea-video',
  queued: '云端排队中',
  bgm_running: '正在生成背景音乐',
  bgm_done: 'BGM 已就绪',
  voice_bootstrap: '正在棚录锁定声纹',
  audio_review: '音频热审中',
  shot_render: '分镜视频渲染中',
  done: '已完成',
};

export const STATUS_LABELS = {
  done: '已完成',
  reused: '已复用',
  skipped_resume: '断点复用',
  running: '渲染中',
  pending: '待生成',
  failed: '失败',
};

export function labelOf(map, value, fallback = '未设置') {
  if (value == null || value === '') return fallback;
  return map[value] || value;
}

export function formatResolutionLabel(res) {
  if (!res) return '未设置';
  const hit = RESOLUTION_PRESETS.find((p) => p.width === Number(res.width) && p.height === Number(res.height));
  const base = hit ? hit.label : `自定义 (${res.width}×${res.height})`;
  return `${base} · ${res.fps || 24} 帧/秒`;
}
