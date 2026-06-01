#!/usr/bin/env node
/**
 * 视频构建流水线 — 源片段拼接 + 字幕修正 + 品牌logo + BGM混音
 *
 * 用法：
 *   node build.cjs                  # 构建全部视频
 *   node build.cjs 清洗之坑           # 按ID过滤
 *   node build.cjs 清洗之坑 --keep    # 保留中间文件
 */
const fs = require("fs");
const path = require("path");
const os = require("os");
const { execSync } = require("child_process");

const ROOT = __dirname;
const CONFIG_PATH = path.join(ROOT, "build-config.json");
const ASSETS = path.join(ROOT, "assets");
const OUTPUT = path.join(ROOT, "output");

// ── 平台检测 & ffmpeg 路径 ────────────────────────────────
const isWSL = os.release().toLowerCase().includes("microsoft") ||
              os.release().toLowerCase().includes("wsl");

// 优先从 build-config.json 的 ffmpeg 字段读取路径
let FFMPEG, FFPROBE;
try {
  const cfgRaw = JSON.parse(fs.readFileSync(CONFIG_PATH, "utf8"));
  if (cfgRaw.ffmpeg) {
    FFMPEG = cfgRaw.ffmpeg.ffmpeg || "D:\\ffmpeg\\bin\\ffmpeg.exe";
    FFPROBE = cfgRaw.ffmpeg.ffprobe || FFMPEG.replace(/ffmpeg\.exe$/i, "ffprobe.exe");
  }
} catch {}
if (!FFMPEG) {
  FFMPEG = isWSL ? "/d/ffmpeg/bin/ffmpeg" : "D:\\ffmpeg\\bin\\ffmpeg.exe";
  FFPROBE = FFMPEG.replace(/ffmpeg\.exe$/i, "ffprobe.exe").replace(/\/ffmpeg$/i, "/ffprobe");
}

// 验证 ffmpeg 可用
try { execSync(`"${FFMPEG}" -version`, { stdio: "ignore" }); }
catch { console.error("❌ 找不到 ffmpeg:", FFMPEG); process.exit(1); }

if (!fs.existsSync(OUTPUT)) fs.mkdirSync(OUTPUT, { recursive: true });

// ── 工具函数 ──────────────────────────────────────────────
function humanSize(bytes) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
}

function escapeFilterText(text) {
  // 转义 drawtext 中的特殊字符：单引号、反斜杠、冒号、百分号
  // 先把 \n 转为 ffmpeg 能识别的换行（不转义反斜杠）
  return text
    .replace(/\\n/g, "\n")
    .replace(/\\/g, "\\\\\\\\")
    .replace(/'/g, "'\\''")
    .replace(/:/g, "\\:")
    .replace(/%/g, "%%");
}

function toFfmpegPath(filePath) {
  // Windows 路径转 ffmpeg 兼容格式（正斜杠）
  return filePath.replace(/\\/g, "/");
}

function probeVideo(filePath) {
  const cmd = `"${FFPROBE}" -v error -select_streams v:0 ` +
    `-show_entries stream=width,height,duration ` +
    `-of json "${filePath}"`;
  const out = execSync(cmd, { encoding: "utf8" });
  const info = JSON.parse(out).streams[0];
  return {
    width: parseInt(info.width),
    height: parseInt(info.height),
    duration: parseFloat(info.duration) || 0,
  };
}

// ── 加载配置 ──────────────────────────────────────────────
function loadConfig() {
  if (!fs.existsSync(CONFIG_PATH)) {
    console.error("❌ 找不到配置文件:", CONFIG_PATH);
    process.exit(1);
  }
  const raw = JSON.parse(fs.readFileSync(CONFIG_PATH, "utf8"));
  const defaults = raw.defaults || {};
  const videos = (raw.videos || []).map(v => {
    const merged = Object.assign({}, defaults, v);
    // corrections 数组不能共享引用
    merged.corrections = v.corrections || defaults.corrections || [];
    return merged;
  });
  return { defaults, videos };
}

// ── 构建 filter_complex ───────────────────────────────────
function buildFilterComplex(video, inputMap) {
  const filters = [];
  // fontfile 用相对路径，避免 Windows 绝对路径的冒号 (D:) 被 ffmpeg 过滤器解析器误判
  const font = video.font;

  // ── 音频链 ──
  if (video.bgm) {
    const bgmIdx = inputMap.bgm;
    const envelope = video.bgmEnvelope;

    if (envelope && envelope.length > 0) {
      // 三段音量包络 + 低通 + 淡出
      let lastAudio = `[${bgmIdx}:a]`;
      let step = 0;

      for (const seg of envelope) {
        const [t0, t1] = seg.time;
        const vol = seg.volume || 1.0;
        const label = `env${step}`;
        filters.push(`${lastAudio}volume=${vol}:enable='between(t,${t0},${t1})'[${label}]`);
        lastAudio = `[${label}]`;
        step++;
      }

      // 低通滤波
      for (const seg of envelope) {
        if (seg.lowpass != null) {
          const [t0, t1] = seg.time;
          const label = `env${step}`;
          filters.push(`${lastAudio}lowpass=f=${seg.lowpass}:enable='between(t,${t0},${t1})'[${label}]`);
          lastAudio = `[${label}]`;
          step++;
        }
      }

      // 淡出
      for (const seg of envelope) {
        if (seg.fadeOut != null) {
          const [t0, t1] = seg.time;
          const fadeStart = t1 - seg.fadeOut;
          const label = `env${step}`;
          filters.push(`${lastAudio}afade=t=out:st=${fadeStart}:d=${seg.fadeOut}[${label}]`);
          lastAudio = `[${label}]`;
          step++;
        }
      }

      filters.push(`${lastAudio}acopy[bgm]`);
    } else {
      // 无包络，简单音量
      filters.push(`[${bgmIdx}:a]volume=${video.bgmVolume}[bgm]`);
    }

    filters.push(`[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=0[aout]`);
  } else {
    filters.push(`[0:a]acopy[aout]`);
  }

  // ── 视频修正链 ──
  let lastVid = "0:v";

  for (let i = 0; i < video.corrections.length; i++) {
    const c = video.corrections[i];
    const textLabel = `v${i}`;
    const escaped = escapeFilterText(c.text);
    const fontSize = c.fontSize || video.fontSize || 36;

    if (c.textOnly) {
      // 纯字幕模式：白字+黑色描边，无黑底
      const fc = c.fontColor || 'white';
      filters.push(
        `[${lastVid}]drawtext=text='${escaped}':` +
        `fontfile='${font}':fontsize=${fontSize}:` +
        `fontcolor=${fc}:borderw=3:bordercolor=black:` +
        `shadowcolor=black:shadowx=2:shadowy=2:` +
        `x=(w-text_w)/2:y=${c.textY}:` +
        `enable='between(t,${c.time[0]},${c.time[1]})'` +
        `[${textLabel}]`
      );
    } else {
      // 黑底白字模式（原有逻辑）
      const boxLabel = `vbox${i}`;
      filters.push(
        `[${lastVid}]drawbox=x=0:y=${c.boxY}:w=iw:h=${c.boxH}:` +
        `color=black:t=fill:enable='between(t,${c.time[0]},${c.time[1]})'` +
        `[${boxLabel}]`
      );
      filters.push(
        `[${boxLabel}]drawtext=text='${escaped}':` +
        `fontfile='${font}':fontsize=${fontSize}:` +
        `fontcolor=${c.fontColor || 'white'}:x=(w-text_w)/2:y=${c.textY}:` +
        `shadowcolor=black:shadowx=2:shadowy=2:` +
        `enable='between(t,${c.time[0]},${c.time[1]})'` +
        `[${textLabel}]`
      );
    }

    lastVid = textLabel;
  }

  // ── Logo 叠加 ──
  const [t0, t1] = video.logoTiming || [0, 0];

  if (video.logoText && t1 > t0) {
    // 文字 logo：黑底黄字
    const logoFontSize = video.logoFontSize || 42;
    const logoBoxY = video.logoBoxY || 580;
    const logoBoxH = video.logoBoxH || 70;
    const logoTextY = video.logoTextY || 590;
    const escaped = escapeFilterText(video.logoText);
    const boxLabel = "logobox";
    const textLabel = "logotext";

    // 黑底居中贴合文字（固定宽度）
    const logoBoxW = video.logoBoxW || (video.logoText.length * logoFontSize + 40);
    const logoBoxX = Math.round((720 - logoBoxW) / 2);
    filters.push(
      `[${lastVid}]drawbox=` +
      `x=${logoBoxX}:y=${logoBoxY}:w=${logoBoxW}:h=${logoBoxH}:` +
      `color=black:t=fill:enable='between(t,${t0},${t1})'` +
      `[${boxLabel}]`
    );
    filters.push(
      `[${boxLabel}]drawtext=text='${escaped}':` +
      `fontfile='${font}':fontsize=${logoFontSize}:` +
      `fontcolor=yellow:x=(w-text_w)/2:y=${logoTextY}:` +
      `enable='between(t,${t0},${t1})'` +
      `[${textLabel}]`
    );
    lastVid = textLabel;
  } else if (video.logo && inputMap.logo !== undefined && t1 > t0) {
    // 图片 logo
    const logoW = video.logoScaleW || 120;
    const logoY = video.logoY || 1700;
    filters.push(`[${inputMap.logo}:v]scale=${logoW}:-1[logo]`);
    filters.push(
      `[${lastVid}][logo]overlay=x=(W-${logoW})/2:y=${logoY}:` +
      `enable='between(t,${t0},${t1})'[vout]`
    );
    lastVid = "vout";
  }

  // 最终输出
  if (lastVid !== "vout") {
    filters.push(`[${lastVid}]copy[vout]`);
  }

  return filters.join(";\n");
}

// ── 构建单个视频 ──────────────────────────────────────────
function buildVideo(video, keepIntermediates) {
  const name = video.id;
  console.log(`\n🎬 构建: ${name}`);

  // ── Step 1: 拼接源片段 ──
  const concatList = path.join(OUTPUT, `${name}_concat.txt`);
  const concatOut = path.join(OUTPUT, `${name}_concat_raw.mp4`);

  // 检查源文件
  const missing = video.clips.filter(c => !fs.existsSync(path.resolve(ROOT, c)));
  if (missing.length > 0) {
    console.error(`  ❌ 缺少源文件: ${missing.join(", ")}`);
    return false;
  }

  // 写入 concat 列表
  const clipLines = video.clips
    .map(c => `file '${toFfmpegPath(path.resolve(ROOT, c))}'`)
    .join("\n");
  fs.writeFileSync(concatList, clipLines);

  console.log(`  拼接 ${video.clips.length} 个片段...`);
  const concatCmd = `"${FFMPEG}" -y -f concat -safe 0 ` +
    `-i "${toFfmpegPath(concatList)}" -c copy "${toFfmpegPath(concatOut)}"`;

  try {
    execSync(concatCmd, { stdio: "pipe" });
  } catch (e) {
    // 自动降级：filter_complex concat 重编码
    console.log(`  快速拼接失败，使用重编码拼接...`);
    const filterInputs = video.clips
      .map((_, i) => `-i "${toFfmpegPath(path.resolve(ROOT, video.clips[i]))}"`)
      .join(" ");
    const filterParts = video.clips
      .map((_, i) => `[${i}:v:0][${i}:a:0]`)
      .join("") + `concat=n=${video.clips.length}:v=1:a=1[outv][outa]`;
    const fallbackCmd = `"${FFMPEG}" -y ${filterInputs} ` +
      `-filter_complex "${filterParts}" ` +
      `-map "[outv]" -map "[outa]" "${toFfmpegPath(concatOut)}"`;
    try {
      execSync(fallbackCmd, { stdio: "pipe" });
    } catch (e2) {
      console.error(`  ❌ 拼接失败:`, e2.message.slice(0, 200));
      fs.unlinkSync(concatList);
      return false;
    }
  }

  // 探测拼接结果
  const probe = probeVideo(concatOut);
  console.log(`  拼接完成: ${probe.width}x${probe.height}, ${probe.duration.toFixed(1)}s`);

  // ── Step 2: 校验修正坐标 ──
  for (const c of video.corrections) {
    if (c.boxY + c.boxH > probe.height) {
      console.warn(`  ⚠️  修正坐标越界: boxY=${c.boxY}+boxH=${c.boxH} > ${probe.height} (视频高度)`);
    }
  }

  // ── Step 3: 构建 filter_complex ──
  const inputs = [concatOut];
  const inputMap = { video: 0 };

  if (video.bgm) {
    const bgmPath = path.resolve(ROOT, video.bgm);
    if (!fs.existsSync(bgmPath)) {
      console.warn(`  ⚠️  BGM 文件不存在: ${video.bgm}，跳过配乐`);
      delete video.bgm;
    } else {
      inputMap.bgm = inputs.length;
      inputs.push(bgmPath);
    }
  }

  if (video.logo) {
    const logoPath = path.resolve(ROOT, video.logo);
    if (!fs.existsSync(logoPath)) {
      console.warn(`  ⚠️  Logo 文件不存在: ${video.logo}，跳过 logo`);
      delete video.logo;
    } else {
      inputMap.logo = inputs.length;
      inputs.push(logoPath);
    }
  }

  const filterComplex = buildFilterComplex(video, inputMap);

  // ── Step 4: 渲染 ──
  const outputPath = path.join(OUTPUT, video.output || `${name}.mp4`);
  const outputPathFF = toFfmpegPath(outputPath);
  const inputArgs = inputs.map(f => `-i "${toFfmpegPath(f)}"`).join(" ");

  const renderCmd =
    `"${FFMPEG}" -y ${inputArgs} ` +
    `-filter_complex "${filterComplex.replace(/\n/g, "")}" ` +
    `-map "[vout]" -map "[aout]" ` +
    `-c:v libx264 -preset fast -crf 23 -pix_fmt yuv420p ` +
    `-c:a aac -b:a 192k ` +
    `"${outputPathFF}"`;

  console.log(`  渲染中...`);
  try {
    execSync(renderCmd, { stdio: "pipe" });
  } catch (e) {
    console.error(`  ❌ 渲染失败:`, e.message.slice(0, 300));
    console.error(`  过滤器:\n${filterComplex}`);
    cleanup(concatList, concatOut, keepIntermediates);
    return false;
  }

  // ── Step 5: 输出信息 ──
  const outStat = fs.statSync(outputPath);
  console.log(`  ✅ 输出: ${outputPath}`);
  console.log(`     大小: ${humanSize(outStat.size)}`);
  console.log(`     分辨率: ${probe.width}x${probe.height}`);
  console.log(`     时长: ${probe.duration.toFixed(1)}s`);
  if (video.corrections.length > 0) {
    console.log(`     修正: ${video.corrections.length} 处字幕`);
  }
  if (video.logo || video.logoText) {
    const [lt0, lt1] = video.logoTiming || [0, 0];
    console.log(`     Logo: ${lt0}-${lt1}s${video.logoText ? ` "${video.logoText}"` : ""}`);
  }

  // ── Step 6: 清理 ──
  cleanup(concatList, concatOut, keepIntermediates);

  return true;
}

function cleanup(concatList, concatOut, keep) {
  if (keep) {
    console.log(`  📦 保留中间文件`);
    return;
  }
  try { fs.unlinkSync(concatList); } catch {}
  try { fs.unlinkSync(concatOut); } catch {}
}

// ── 主流程 ────────────────────────────────────────────────
(async () => {
  const filter = process.argv[2] || null;
  const keepIntermediates = process.argv.includes("--keep");
  const { videos } = loadConfig();

  let targets = videos;
  if (filter) {
    targets = videos.filter(v => v.id.includes(filter));
    if (targets.length === 0) {
      console.error(`❌ 未匹配到视频: "${filter}"`);
      process.exit(1);
    }
  }

  console.log(`📦 AutoCut 视频构建流水线`);
  console.log(`   ffmpeg: ${FFMPEG}`);
  console.log(`   目标: ${targets.length} 个视频`);

  let ok = 0, fail = 0;
  for (const video of targets) {
    if (buildVideo(video, keepIntermediates)) ok++;
    else fail++;
  }

  console.log(`\n🎉 完成: ${ok} 成功, ${fail} 失败`);
  if (fail > 0) process.exit(1);
})();
