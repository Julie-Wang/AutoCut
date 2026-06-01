#!/usr/bin/env node
/**
 * 轻量渲染器 - 使用系统 Chrome + Puppeteer 截图合成视频
 *
 * 用法：node render.cjs [视频id]
 */
const fs = require("fs");
const path = require("path");
const { execSync } = require("child_process");

const ROOT = __dirname;
const COMPOSITIONS = path.join(ROOT, "compositions");
const OUTPUT = path.join(ROOT, "output");
const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const FPS = 30;
const DURATION = 30;
const TOTAL_FRAMES = FPS * DURATION;

if (!fs.existsSync(OUTPUT)) fs.mkdirSync(OUTPUT, { recursive: true });

// 获取 composition 文件列表
const filter = process.argv[2] || null;
let files = fs.readdirSync(COMPOSITIONS).filter(f => f.endsWith(".html"));
if (filter) files = files.filter(f => f.includes(filter));
if (files.length === 0) { console.log("未找到 composition 文件"); process.exit(1); }

async function renderComposition(file) {
  const puppeteer = require("puppeteer-core");
  const name = path.basename(file, ".html");
  const htmlPath = path.resolve(COMPOSITIONS, file);
  const fileUrl = "file:///" + htmlPath.replace(/\\/g, "/");
  const frameDir = path.join(OUTPUT, `${name}_frames`);
  if (!fs.existsSync(frameDir)) fs.mkdirSync(frameDir, { recursive: true });

  console.log(`\n🎬 渲染: ${name}`);

  // 先关闭已有的 Chrome
  try { execSync("taskkill /F /IM chrome.exe 2>nul", { stdio: "ignore" }); } catch(e) {}
  await new Promise(r => setTimeout(r, 1000));

  // 启动 browser
  console.log(`  启动 Chrome...`);
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: "new",
    args: [
      "--no-sandbox",
      "--disable-gpu",
      "--disable-extensions",
      "--disable-background-networking",
      "--window-size=1080,1920",
    ],
  });

  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1080, height: 1920 });

    console.log(`  加载页面...`);
    await page.goto(fileUrl, { waitUntil: "networkidle0", timeout: 30000 });

    // 等 GSAP 就绪
    await page.waitForFunction("typeof gsap !== 'undefined'", { timeout: 10000 });

    // 等视频就绪
    const hasVideo = await page.evaluate(() => {
      const v = document.getElementById("bg-video");
      return !!v && v.readyState >= 1;
    });
    if (hasVideo) {
      console.log(`  视频就绪`);
    } else {
      console.log(`  无视频背景，使用纯色背景`);
    }
    console.log(`  GSAP 就绪`);

    console.log(`  共 ${TOTAL_FRAMES} 帧 (${FPS}fps × ${DURATION}s)`);

    // 逐帧截图
    for (let frame = 0; frame < TOTAL_FRAMES; frame++) {
      const time = frame / FPS;

      // seek 视频 + GSAP timeline
      await page.evaluate(async (t) => {
        // seek 视频
        const video = document.getElementById("bg-video");
        if (video && video.readyState >= 2) {
          video.currentTime = t;
          // 等视频 seek 完成
          await new Promise((resolve) => {
            const onSeeked = () => { video.removeEventListener("seeked", onSeeked); resolve(); };
            video.addEventListener("seeked", onSeeked);
            // 超时兜底
            setTimeout(resolve, 100);
          });
        }
        // seek GSAP
        if (window.__timelines) {
          Object.values(window.__timelines).forEach(tl => tl.time(t));
        }
      }, time);

      // 截图
      const screenshot = await page.screenshot({
        clip: { x: 0, y: 0, width: 1080, height: 1920 },
        type: "png",
      });

      // 保存帧
      const frameFile = path.join(frameDir, `frame_${String(frame).padStart(4, "0")}.png`);
      fs.writeFileSync(frameFile, screenshot);

      if (frame % 30 === 0) {
        console.log(`  帧 ${frame}/${TOTAL_FRAMES} (${Math.round(time)}s)`);
      }
    }

    console.log(`  截图完成，合成视频...`);

    // 用 ffmpeg 合成视频（配乐+旁白混音）
    const outputPath = path.join(OUTPUT, `${name}.mp4`);
    const audioSource = path.resolve(ROOT, "assets", "bg.mp4");
    const bgmSource = path.resolve(ROOT, "assets", "bgm.mp3");
    const hasBgm = fs.existsSync(bgmSource);
    try {
      let ffmpegCmd;
      if (hasBgm) {
        // 有配乐：旁白 + BGM 混音（按文档三段音量包络）
        // BGM: 0-10s 60%+低通, 10-20s 75%, 20-30s 85%+淡出
        ffmpegCmd =
          `ffmpeg -y -framerate ${FPS} -i "${frameDir}/frame_%04d.png" ` +
          `-i "${audioSource}" -i "${bgmSource}" ` +
          `-filter_complex ` +
          `"[1:a]volume=1.0[voice];` +
          `[2:a]volume=0.6:enable='lt(t,10)'[bgm1];` +
          `[bgm1]volume=0.75:enable='between(t,10,20)'[bgm2];` +
          `[bgm2]volume=0.85:enable='gt(t,20)'[bgm3];` +
          `[bgm3]lowpass=f=3000:enable='lt(t,10)'[bgm4];` +
          `[bgm4]afade=t=out:st=28:d=2[bgm_final];` +
          `[voice][bgm_final]amix=inputs=2:duration=first:dropout_transition=0[a]" ` +
          `-map 0:v -map "[a]" ` +
          `-c:v libx264 -pix_fmt yuv420p -preset fast -crf 23 ` +
          `-c:a aac -b:a 128k -shortest ` +
          `"${outputPath}"`;
      } else {
        // 无配乐：只有旁白
        ffmpegCmd =
          `ffmpeg -y -framerate ${FPS} -i "${frameDir}/frame_%04d.png" ` +
          `-i "${audioSource}" ` +
          `-c:v libx264 -pix_fmt yuv420p -preset fast -crf 23 ` +
          `-c:a aac -b:a 128k -shortest ` +
          `"${outputPath}"`;
      }
      execSync(ffmpegCmd, { stdio: "pipe" });
      console.log(`  ✅ 输出: ${outputPath}${hasBgm ? " (含配乐)" : ""}`);
    } catch (e) {
      console.log(`  ❌ ffmpeg 失败: ${e.message}`);
      console.log(`  帧文件在: ${frameDir}`);
    }

  } finally {
    await browser.close();
    // 清理残余 Chrome
    try { execSync("taskkill /F /IM chrome.exe 2>nul", { stdio: "ignore" }); } catch(e) {}
  }
}

(async () => {
  for (const file of files) {
    await renderComposition(file);
  }
  console.log("\n🎉 全部完成！");
})();
