#!/usr/bin/env node
/**
 * Universal parallel Canvas 2D -> FFmpeg renderer for `music-ranking-video`.
 *
 * Usage:
 *   node render_video.js --project <dir> --scene <scene.html> --preview
 *   node render_video.js --project <dir> --scene <scene.html> --workers 6 --encoder auto
 */

const fs = require('fs');
const path = require('path');
const http = require('http');
const { spawn, execSync } = require('child_process');

function loadPlaywright() {
  const candidates = [
    'playwright-core',
    path.join(process.cwd(), 'node_modules', 'playwright-core'),
    path.join(__dirname, 'node_modules', 'playwright-core'),
  ];
  for (const mod of candidates) {
    try {
      return require(mod);
    } catch (_) {}
  }
  console.error('Error: `playwright-core` not found. Install it in your workspace or renderer folder via `npm install playwright-core`.');
  process.exit(1);
}

function parseArgs(argv) {
  const out = {
    project: process.cwd(),
    scene: path.join(__dirname, '..', 'templates', 'scene.html'),
    preview: false,
    workers: 6,
    encoder: 'auto',
    output: '',
    chrome: '',
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--preview') out.preview = true;
    else if (a === '--project' && argv[i + 1]) out.project = path.resolve(argv[++i]);
    else if (a === '--scene' && argv[i + 1]) out.scene = path.resolve(argv[++i]);
    else if (a === '--output' && argv[i + 1]) out.output = path.resolve(argv[++i]);
    else if (a === '--workers' && argv[i + 1]) out.workers = Math.max(1, parseInt(argv[++i], 10) || 4);
    else if (a === '--encoder' && argv[i + 1]) out.encoder = argv[++i];
    else if (a === '--chrome' && argv[i + 1]) out.chrome = argv[++i];
  }
  return out;
}

function detectChrome(explicit) {
  if (explicit && fs.existsSync(explicit)) return explicit;
  const candidates = [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  return undefined; // let Playwright use bundled Chromium if present
}

function detectEncoder(requested) {
  if (requested === 'nvenc') return 'nvenc';
  if (requested === 'x264') return 'x264';
  try {
    const out = execSync('ffmpeg -hide_banner -encoders', { encoding: 'utf-8', stdio: ['ignore', 'pipe', 'ignore'] });
    if (out.includes('h264_nvenc')) {
      // Quick probe whether NVENC driver is actually available
      try {
        execSync('ffmpeg -hide_banner -loglevel error -f lavfi -i color=c=black:s=64x64:d=0.1 -c:v h264_nvenc -f null -', { stdio: 'ignore' });
        return 'nvenc';
      } catch (_) {}
    }
  } catch (_) {}
  return 'x264';
}

function startStaticServer(sceneHtml, coversDir) {
  return new Promise(resolve => {
    const server = http.createServer((req, res) => {
      const cleanUrl = (req.url || '/').split('?')[0];
      if (cleanUrl === '/' || cleanUrl === '/scene.html') {
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
        fs.createReadStream(sceneHtml).pipe(res);
      } else if (cleanUrl.startsWith('/covers/')) {
        const fname = path.basename(cleanUrl);
        const fpath = path.join(coversDir, fname);
        if (fs.existsSync(fpath)) {
          res.writeHead(200, { 'Content-Type': 'image/jpeg', 'Access-Control-Allow-Origin': '*' });
          fs.createReadStream(fpath).pipe(res);
        } else {
          res.writeHead(404);
          res.end('Not found');
        }
      } else {
        res.writeHead(404);
        res.end('Not found');
      }
    });
    server.listen(0, '127.0.0.1', () => resolve({ server, port: server.address().port }));
  });
}

function runFFmpeg(args) {
  return new Promise((resolve, reject) => {
    const p = spawn('ffmpeg', args, { stdio: ['ignore', 'pipe', 'pipe'] });
    let err = '';
    p.stderr.on('data', d => { err += d.toString(); });
    p.on('close', code => code === 0 ? resolve() : reject(new Error(`ffmpeg exited ${code}: ${err.slice(-600)}`)));
  });
}

async function renderChunk(browser, baseUrl, timeline, fftBase64, startF, endF, chunkIdx, outPath, encoder) {
  const context = await browser.newContext({ viewport: { width: timeline.width, height: timeline.height }, deviceScaleFactor: 1 });
  const page = await context.newPage();
  await page.goto(`${baseUrl}/scene.html`, { waitUntil: 'load' });
  await page.evaluate(
    ([tl, fft, covUrl]) => window.initRenderer(tl, fft, covUrl),
    [timeline, fftBase64, `${baseUrl}/covers`]
  );

  const encArgs = encoder === 'nvenc'
    ? ['-c:v', 'h264_nvenc', '-preset', 'p5', '-rc', 'vbr', '-cq', '19', '-b:v', '12M', '-maxrate', '20M']
    : ['-c:v', 'libx264', '-preset', 'medium', '-crf', '18'];

  const ffArgs = [
    '-y', '-hide_banner', '-loglevel', 'error',
    '-f', 'image2pipe', '-vcodec', 'mjpeg', '-r', String(timeline.fps), '-i', 'pipe:0',
    ...encArgs,
    '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
    outPath,
  ];
  const ff = spawn('ffmpeg', ffArgs, { stdio: ['pipe', 'ignore', 'pipe'] });
  let ffErr = '';
  ff.stderr.on('data', d => { ffErr += d.toString(); });

  const total = endF - startF;
  const t0 = Date.now();
  for (let fi = startF; fi < endF; fi++) {
    const dataUrl = await page.evaluate(idx => {
      window.renderFrame(idx);
      return document.getElementById('c').toDataURL('image/jpeg', 0.95);
    }, fi);
    const buf = Buffer.from(dataUrl.slice(23), 'base64');
    if (!ff.stdin.write(buf)) {
      await new Promise(r => ff.stdin.once('drain', r));
    }
    const done = fi - startF + 1;
    if (done % 250 === 0 || done === total) {
      const rate = (done / Math.max((Date.now() - t0) / 1000, 0.01)).toFixed(1);
      console.log(`[Worker ${chunkIdx}] ${done}/${total} frames (${rate} fps)`);
    }
  }
  ff.stdin.end();
  await new Promise((resolve, reject) => {
    ff.on('close', code => code === 0 ? resolve() : reject(new Error(`Worker ${chunkIdx} ffmpeg failed (${code}): ${ffErr.slice(-500)}`)));
  });
  await context.close();
}

async function main() {
  const args = parseArgs(process.argv);
  const { chromium } = loadPlaywright();

  const assetsDir = path.join(args.project, 'assets');
  const coversDir = path.join(assetsDir, 'covers');
  const timelinePath = path.join(assetsDir, 'timeline.json');
  const fftPath = path.join(assetsDir, 'fft_frames.bin');
  const masterWav = path.join(assetsDir, 'master_audio.wav');
  const previewDir = path.join(assetsDir, 'previews');
  const chunksDir = path.join(assetsDir, 'chunks');

  const timeline = JSON.parse(fs.readFileSync(timelinePath, 'utf-8'));
  const fftBase64 = fs.readFileSync(fftPath).toString('base64');
  const finalMp4 = args.output || path.join(args.project, 'music_ranking_video.mp4');

  const { server, port } = await startStaticServer(args.scene, coversDir);
  const baseUrl = `http://127.0.0.1:${port}`;
  const chromePath = detectChrome(args.chrome);

  const launchOpts = {
    headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--ignore-gpu-blocklist'],
  };
  if (chromePath) launchOpts.executablePath = chromePath;

  const browser = await chromium.launch(launchOpts);
  try {
    if (args.preview) {
      fs.mkdirSync(previewDir, { recursive: true });
      const context = await browser.newContext({ viewport: { width: timeline.width, height: timeline.height }, deviceScaleFactor: 1 });
      const page = await context.newPage();
      await page.goto(`${baseUrl}/scene.html`, { waitUntil: 'load' });
      await page.evaluate(
        ([tl, fft, covUrl]) => window.initRenderer(tl, fft, covUrl),
        [timeline, fftBase64, `${baseUrl}/covers`]
      );

      const fps = timeline.fps;
      const targets = [];
      const totalSongs = timeline.total_songs || timeline.all_songs.length;
      const sampleRanks = new Set([totalSongs, Math.ceil(totalSongs / 2), 10, 6, 5, 4, 3, 2, 1]);

      for (const s of timeline.segments) {
        if (s.type === 'bumper') {
          if (s.kind === 'no1') {
            targets.push(['bumper_no1_countdown', Math.floor((s.start + s.duration * 0.44) * fps)]);
            targets.push(['bumper_no1_reveal', Math.floor((s.start + s.duration * 0.88) * fps)]);
          } else {
            targets.push([`bumper_${s.kind}`, Math.floor((s.start + s.duration * 0.52) * fps)]);
          }
        } else if (s.type === 'stats') {
          targets.push([s.kind, Math.floor((s.start + Math.min(4.0, s.duration * 0.45)) * fps)]);
        } else if (sampleRanks.has(s.rank)) {
          if (s.intro_dur && s.intro_dur > 0) {
            targets.push([`intro_rank_${String(s.rank).padStart(2, '0')}_act1`, Math.floor((s.start + s.intro_dur * 0.30) * fps)]);
            targets.push([`intro_rank_${String(s.rank).padStart(2, '0')}_act2`, Math.floor((s.start + s.intro_dur * 0.72) * fps)]);
            const slamOff = s.rank === 1 ? 0.34 : (s.rank <= 3 ? 0.28 : 0.16);
            targets.push([`cd_enter_rank_${String(s.rank).padStart(2, '0')}`, Math.floor((s.start + s.intro_dur + slamOff) * fps)]);
            targets.push([`rank_${String(s.rank).padStart(2, '0')}_${s.tier}`, Math.floor((s.start + s.intro_dur + Math.min(5.5, (s.post_dur || 10) * 0.5)) * fps)]);
          } else {
            targets.push([`rank_${String(s.rank).padStart(2, '0')}_${s.tier}`, Math.floor((s.start + Math.min(4.2, s.duration * 0.45)) * fps)]);
          }
        }
      }

      for (const [name, fi] of targets) {
        const clampedF = Math.max(0, Math.min(timeline.total_frames - 1, fi));
        const dataUrl = await page.evaluate(idx => {
          window.renderFrame(idx);
          return document.getElementById('c').toDataURL('image/png');
        }, clampedF);
        fs.writeFileSync(path.join(previewDir, `${name}.png`), Buffer.from(dataUrl.slice(22), 'base64'));
        console.log(`Preview saved: ${name}.png (frame ${clampedF})`);
      }
      await context.close();
      console.log(`Preview QA complete! Images written to: ${previewDir}`);
    } else {
      const encoder = detectEncoder(args.encoder);
      console.log(`Rendering ${timeline.total_frames} frames with ${args.workers} workers using encoder=${encoder}...`);
      fs.mkdirSync(chunksDir, { recursive: true });
      const chunkSize = Math.ceil(timeline.total_frames / args.workers);
      const jobs = [];
      const chunkPaths = [];

      const t0 = Date.now();
      for (let w = 0; w < args.workers; w++) {
        const sf = w * chunkSize;
        const ef = Math.min(timeline.total_frames, sf + chunkSize);
        if (sf >= timeline.total_frames) break;
        const cp = path.join(chunksDir, `chunk_${w}.mp4`);
        chunkPaths.push(cp);
        jobs.push(renderChunk(browser, baseUrl, timeline, fftBase64, sf, ef, w, cp, encoder));
      }
      await Promise.all(jobs);
      console.log(`All ${chunkPaths.length} chunks rendered in ${((Date.now() - t0) / 1000).toFixed(1)}s`);

      const listFile = path.join(chunksDir, 'concat.txt');
      fs.writeFileSync(listFile, chunkPaths.map(p => `file '${p.replace(/\\/g, '/')}'`).join('\n'), 'utf-8');
      const tempOut = finalMp4 + '.new.mp4';

      await runFFmpeg([
        '-y', '-hide_banner', '-loglevel', 'error',
        '-f', 'concat', '-safe', '0', '-i', listFile,
        '-i', masterWav,
        '-c:v', 'copy',
        '-c:a', 'aac', '-b:a', '256k', '-ar', '44100',
        '-shortest', '-movflags', '+faststart',
        tempOut,
      ]);

      if (fs.existsSync(tempOut) && fs.statSync(tempOut).size > 500_000) {
        if (fs.existsSync(finalMp4)) fs.unlinkSync(finalMp4);
        fs.renameSync(tempOut, finalMp4);
      }
      fs.rmSync(chunksDir, { recursive: true, force: true });
      const mb = (fs.statSync(finalMp4).size / 1024 / 1024).toFixed(2);
      console.log(`SUCCESS! Final video: ${finalMp4} (${mb} MB)`);
    }
  } finally {
    await browser.close();
    server.close();
  }
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
