/**
 * Codifica la secuencia de fotogramas de Remotion a MP4 (H.264)
 * Y multiplexa la banda sonora de audio (AAC) si se proporciona.
 *
 * Utiliza WebCodecs (VideoEncoder + AudioEncoder) dentro del navegador Edge/Chrome
 * y mp4-muxer.
 */
const fs = require("fs");
const http = require("http");
const path = require("path");
const puppeteer = require("puppeteer-core");

const ROOT = path.resolve(__dirname, "..");
const args = process.argv.slice(2);
const FRAMES_DIR = args[0] ? path.resolve(args[0]) : path.join(ROOT, "out", "frames");
const OUTPUT = args[1] ? path.resolve(args[1]) : path.join(ROOT, "out", "video.mp4");
const WIDTH = args[2] ? parseInt(args[2], 10) : 1920;
const HEIGHT = args[3] ? parseInt(args[3], 10) : 1080;
const FPS = args[4] ? parseInt(args[4], 10) : 60;
const AUDIO_FILE = args[5] ? path.resolve(args[5]) : path.join(ROOT, "public", "teaser-soundtrack.wav");

const candidates = [
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  path.join(
    ROOT,
    "node_modules/.remotion/chrome-headless-shell/win64/chrome-headless-shell-win64/chrome-headless-shell.exe"
  ),
];

(async () => {
  const frames = fs
    .readdirSync(FRAMES_DIR)
    .filter((f) => /\.(jpe?g|png)$/i.test(f))
    .sort();
  if (!frames.length) throw new Error("No hay fotogramas en " + FRAMES_DIR);

  const hasAudio = fs.existsSync(AUDIO_FILE);
  let audioBase64 = null;
  if (hasAudio) {
    console.log("Multiplexando banda sonora:", AUDIO_FILE);
    audioBase64 = fs.readFileSync(AUDIO_FILE).toString("base64");
  } else {
    console.log("No se detectó archivo de audio, renderizando solo vídeo.");
  }

  const muxerSrc = fs.readFileSync(
    path.join(ROOT, "node_modules", "mp4-muxer", "build", "mp4-muxer.js"),
    "utf8"
  );

  // localhost es un "secure context", necesario para WebCodecs
  const server = http.createServer((_, res) => {
    res.writeHead(200, { "Content-Type": "text/html" });
    res.end("<!doctype html><html><body></body></html>");
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const baseUrl = `http://localhost:${server.address().port}/`;
  process.on("exit", () => server.close());

  let lastErr;
  for (const exe of candidates.filter((p) => fs.existsSync(p))) {
    let browser;
    try {
      console.log("Usando navegador:", exe);
      browser = await puppeteer.launch({
        executablePath: exe,
        headless: true,
        args: ["--no-first-run", "--disable-extensions"],
      });
      const page = await browser.newPage();
      page.on("console", (m) => console.log("[browser]", m.text()));
      await page.goto(baseUrl);
      await page.addScriptTag({ content: muxerSrc });

      await page.evaluate(
        async (w, h, fps, hasAudio, audioB64) => {
          const codecs = ["avc1.640028", "avc1.4d0028", "avc1.42e028"];
          let config;
          for (const codec of codecs) {
            const c = { codec, width: w, height: h, bitrate: 12_000_000, framerate: fps, avc: { format: "avc" } };
            const s = await VideoEncoder.isConfigSupported(c);
            if (s.supported) { config = c; break; }
          }
          if (!config) throw new Error("H.264 no soportado por VideoEncoder");
          console.log("Codec de vídeo: " + config.codec);

          const muxerOptions = {
            target: new Mp4Muxer.ArrayBufferTarget(),
            video: { codec: "avc", width: w, height: h, frameRate: fps },
            fastStart: "in-memory",
          };

          let audioEncoder = null;
          let audioBuffer = null;
          if (hasAudio && audioB64) {
            muxerOptions.audio = {
              codec: "aac",
              numberOfChannels: 2,
              sampleRate: 44100
            };
          }

          const muxer = new Mp4Muxer.Muxer(muxerOptions);

          const encoder = new VideoEncoder({
            output: (chunk, meta) => muxer.addVideoChunk(chunk, meta),
            error: (e) => { window.__encErr = e; },
          });
          encoder.configure(config);

          if (hasAudio && audioB64) {
            audioEncoder = new AudioEncoder({
              output: (chunk, meta) => muxer.addAudioChunk(chunk, meta),
              error: (e) => { window.__encErr = e; },
            });
            audioEncoder.configure({
              codec: "mp4a.40.2",
              sampleRate: 44100,
              numberOfChannels: 2,
              bitrate: 192000
            });

            // Decodificar el archivo WAV en el navegador usando AudioContext
            const audioCtx = new AudioContext({ sampleRate: 44100 });
            const binary = atob(audioB64);
            const len = binary.length;
            const bytes = new Uint8Array(len);
            for (let i = 0; i < len; i++) bytes[i] = binary.charCodeAt(i);
            audioBuffer = await audioCtx.decodeAudioData(bytes.buffer);

            // Codificar el audio en trozos de AudioData
            const sampleRate = audioBuffer.sampleRate;
            const numFrames = audioBuffer.length;
            const chunkSize = 1024; // tamaño estándar por paquete AAC

            for (let offset = 0; offset < numFrames; offset += chunkSize) {
              const currentChunk = Math.min(chunkSize, numFrames - offset);
              const planarData = new Float32Array(currentChunk * 2);
              const ch0 = audioBuffer.getChannelData(0).subarray(offset, offset + currentChunk);
              const ch1 = (audioBuffer.numberOfChannels > 1 ? audioBuffer.getChannelData(1) : audioBuffer.getChannelData(0)).subarray(offset, offset + currentChunk);

              planarData.set(ch0, 0);
              planarData.set(ch1, currentChunk);

              const audioData = new AudioData({
                format: "f32-planar",
                sampleRate,
                numberOfFrames: currentChunk,
                numberOfChannels: 2,
                timestamp: Math.round((offset / sampleRate) * 1e6),
                data: planarData
              });

              audioEncoder.encode(audioData);
              audioData.close();
              while (audioEncoder.encodeQueueSize > 12) await new Promise((r) => setTimeout(r, 4));
            }
            await audioEncoder.flush();
            console.log("Audio AAC codificado y multiplexado exitosamente.");
          }

          window.__enc = { muxer, encoder, i: 0, fps };
        },
        WIDTH,
        HEIGHT,
        FPS,
        hasAudio,
        audioBase64
      );

      for (let i = 0; i < frames.length; i++) {
        const b64 = fs.readFileSync(path.join(FRAMES_DIR, frames[i])).toString("base64");
        await page.evaluate(async (data) => {
          if (window.__encErr) throw window.__encErr;
          const { encoder, fps } = window.__enc;
          const blob = await (await fetch("data:image/jpeg;base64," + data)).blob();
          const bmp = await createImageBitmap(blob);
          const idx = window.__enc.i++;
          const frame = new VideoFrame(bmp, {
            timestamp: Math.round((idx * 1e6) / fps),
            duration: Math.round(1e6 / fps),
          });
          encoder.encode(frame, { keyFrame: idx % 60 === 0 });
          frame.close();
          bmp.close();
          while (encoder.encodeQueueSize > 8) await new Promise((r) => setTimeout(r, 5));
        }, b64);
        if ((i + 1) % 150 === 0 || i === frames.length - 1)
          console.log(`Codificado ${i + 1}/${frames.length} fotogramas`);
      }

      const out = await page.evaluate(async () => {
        const { encoder, muxer } = window.__enc;
        await encoder.flush();
        if (window.__encErr) throw window.__encErr;
        muxer.finalize();
        const bytes = new Uint8Array(muxer.target.buffer);
        let s = "";
        for (let i = 0; i < bytes.length; i += 0x8000)
          s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
        return btoa(s);
      });

      fs.writeFileSync(OUTPUT, Buffer.from(out, "base64"));
      console.log(`✔ ${OUTPUT} (${(fs.statSync(OUTPUT).size / 1e6).toFixed(2)} MB)`);
      await browser.close();
      server.close();
      return;
    } catch (e) {
      lastErr = e;
      console.warn("Falló con", exe, "→", e.message);
      if (browser) await browser.close().catch(() => {});
    }
  }
  throw lastErr || new Error("No se encontró ningún navegador Chromium");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
