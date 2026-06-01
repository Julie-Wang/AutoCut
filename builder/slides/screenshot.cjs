// screenshot.cjs — Puppeteer截图脚本
// 用法: node screenshot.cjs --chrome <path> --html <path> --out <dir> --count <n> --width <w> --height <h>
const puppeteer = require('puppeteer-core');
const path = require('path');

function parseArgs() {
  const args = {};
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 2) {
    args[argv[i].replace('--', '')] = argv[i + 1];
  }
  return args;
}

async function main() {
  const args = parseArgs();
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  const browser = await puppeteer.launch({
    executablePath: args.chrome,
    headless: 'new',
    args: ['--no-sandbox', '--disable-setuid-sandbox']
  });

  const page = await browser.newPage();
  await page.setViewport({
    width: parseInt(args.width || 1280),
    height: parseInt(args.height || 720)
  });

  const fileUrl = 'file:///' + args.html.replace(/\\/g, '/');
  console.log('Opening:', fileUrl);
  await page.goto(fileUrl, { waitUntil: 'networkidle0', timeout: 30000 });
  await sleep(2000);

  const count = parseInt(args.count || 12);
  for (let i = 1; i <= count; i++) {
    const outFile = path.join(args.out, `slide_${String(i).padStart(2, '0')}.png`);
    await page.screenshot({ path: outFile });
    console.log(`  slide_${String(i).padStart(2, '0')}.png`);

    if (i < count) {
      await page.keyboard.press('ArrowRight');
      await sleep(800);
    }
  }

  await browser.close();
  console.log(`Done: ${count} slides captured.`);
}

main().catch(e => { console.error(e.message); process.exit(1); });
