/* Shared resource display helpers. Loaded before the legacy page controller. */
function cleanTitle(title) {
  if (!title) return '未知标题';
  // 清理标题：去掉多余元数据
  let t = title
    .replace(/\d{4}[-/]\d{2}[-/]\d{2}/g, '') // 日期
    .replace(/(bd|hd|4k|1080p|720p|2160p)/gi, '') // 画质
    .replace(/[中英简繁日韩双字幕语]+/g, '') // 字幕
    .replace(/[　\s]+/g, ' ') // 全角空格
    .replace(/[-_]+/g, ' ') // 分隔符
    .replace(/\.(mp4|mkv|avi|rmvb|torrent)$/i, '') // 扩展名
    .replace(/(夸克|百度|阿里|迅雷|天翼|115|UC|PikPak|磁力)/gi, '') // 来源
    .replace(/(电影|剧集|动漫|综艺|纪录片)/g, '') // 类型
    .replace(/(国语|粤语|英语|日语|韩语)/g, '') // 语言
    .replace(/[|｜·]+/g, ' ') // 分隔符
    .replace(/\s+/g, ' ') // 多空格
    .trim();
  // 截取前30字符
  if (t.length > 35) t = t.substring(0, 35) + '...';
  return t || title.substring(0, 30);
}

function sourceKey(source) {
  return String(source || '').replace(/^plugin:/i, '').trim();
}

function getSourceColor(source) {
  const key = sourceKey(source);
  const colors = {
    quark: '#e4a853', aliyun: '#58a6ff', baidu: '#3fb950', xunlei: '#f85149',
    tianyi: '#bc8cff', '115': '#ff7b72', uc: '#79c0ff', pikpak: '#d2a8ff',
    guangya: '#fbbf24', magnet: '#c084fc', thunder: '#22d3ee', '123': '#fb923c',
    yidong: '#4ade80', thepiratebay: '#94a3b8', nyaa: '#94a3b8', hunhepan: '#a3a3a3'
  };
  return colors[key] || 'var(--text-muted)';
}

function detectSource(url) {
  if (!url) return '';
  url = url.toLowerCase();
  if (url.startsWith('magnet:')) return 'magnet';
  if (url.startsWith('thunder://')) return 'thunder';
  if (url.includes('pan.quark.cn') || url.includes('quark.cn')) return 'quark';
  if (url.includes('www.alipan.com') || url.includes('aliyundrive.com') || url.includes('alipan.com')) return 'aliyun';
  if (url.includes('pan.baidu.com') || url.includes('yun.baidu.com')) return 'baidu';
  if (url.includes('pan.xunlei.com') || url.includes('xunlei.com')) return 'xunlei';
  if (url.includes('cloud.189.cn') || url.includes('tianyi')) return 'tianyi';
  if (url.includes('115.com') || url.includes('115cdn.com')) return '115';
  if (url.includes('drive.uc.cn') || url.includes('www.uc.cn')) return 'uc';
  if (url.includes('mypikpak.com') || url.includes('pikpak')) return 'pikpak';
  if (url.includes('www.123pan.com') || url.includes('123pan.com') || url.includes('123云盘')) return '123';
  if (url.includes('yun.139.com') || url.includes('移动云')) return 'yidong';
  if (url.includes('wenshuliu')) return 'wenshuliu';
  if (url.includes('kuake')) return 'kuake';
  if (url.includes('mzclk')) return 'mzclk';
  return '';
}

function getSourceName(source) {
  if (!source) return '未知';
  const key = sourceKey(source);
  const names = {
    quark: '夸克网盘', aliyun: '阿里云盘', baidu: '百度网盘', xunlei: '迅雷网盘',
    tianyi: '天翼网盘', '115': '115网盘', uc: 'UC网盘', pikpak: 'PikPak',
    guangya: '光鸭盘', magnet: '磁力', thunder: '迅雷链',
    quark4k: '夸克4K', yuhuage: '玉花阁', thepiratebay: '海盗湾', nyaa: 'Nyaa',
    hunhepan: '混合盘', xiaozhang: '小张', wanou: '万欧', mizixing: '米子星',
    muou: '木偶', duoduo: '多多', qupanshe: '趣盘社', aikanzy: '爱看资源',
    ash: 'Ash', kkv: 'KKV', daishudj: '带书DJ', jutoushe: '聚头社',
    ouge: '欧哥', labi: '辣笔', u3c3: 'U3C3', mobile: '移动端', '123': '123云盘', yidong: '移动云'
  };
  return names[key] || key;
}
