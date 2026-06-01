#!/usr/bin/env node
/**
 * 小拇指视频模板生成器
 *
 * 用法：
 *   node generate.js                    # 生成所有视频的 HTML
 *   node generate.js 地段之死            # 只生成指定视频
 *
 * 读取 script-data.json 中的数据，替换模板占位符，
 * 输出到 compositions/ 目录，然后用 hyperframes render 渲染。
 */

const fs = require("fs");
const path = require("path");

const ROOT = __dirname;
const TEMPLATE = path.join(ROOT, "template.html");
const DATA = path.join(ROOT, "script-data.json");
const OUT_DIR = path.join(ROOT, "compositions");

// 确保输出目录存在
if (!fs.existsSync(OUT_DIR)) fs.mkdirSync(OUT_DIR, { recursive: true });

// 读取数据和模板
const { videos } = JSON.parse(fs.readFileSync(DATA, "utf-8"));
const template = fs.readFileSync(TEMPLATE, "utf-8");

// 命令行参数过滤
const filter = process.argv[2] || null;

const targets = filter ? videos.filter((v) => v.id.includes(filter)) : videos;

if (targets.length === 0) {
  console.log(`未找到匹配 "${filter}" 的视频`);
  process.exit(1);
}

for (const v of targets) {
  // 把视频文件转为 base64 data URL，避免 file:// 加载限制
  const videoPath = v.video || "";
  let videoUrl = "";
  if (videoPath) {
    const videoAbsPath = path.resolve(ROOT, videoPath);
    const videoBuf = fs.readFileSync(videoAbsPath);
    videoUrl = `data:video/mp4;base64,${videoBuf.toString("base64")}`;
    console.log(`  ${v.id}: 视频 ${videoPath} (${(videoBuf.length / 1024 / 1024).toFixed(1)}MB)`);
  }

  let html = template
    .replace(/{{cover}}/g, v.cover)
    .replace(/{{line1}}/g, v.line1)
    .replace(/{{line2}}/g, v.line2)
    .replace(/{{line3}}/g, v.line3)
    .replace(/{{quote}}/g, v.quote)
    .replace(/{{video}}/g, videoUrl)
    .replace(/{{id}}/g, v.id);

  // 给 root div 加上 data-composition-id 和 class="clip"
  html = html.replace(
    /<div id="root"/,
    `<div id="root" class="clip" data-composition-id="${v.id}"`
  );

  const outFile = path.join(OUT_DIR, `${v.id}.html`);
  fs.writeFileSync(outFile, html, "utf-8");
  console.log(`✓ ${v.id}.html`);
}

console.log(`\n共生成 ${targets.length} 个文件到 compositions/`);
console.log(`\n渲染命令：`);
console.log(`  npx hyperframes render compositions/${targets[0].id}.html`);
