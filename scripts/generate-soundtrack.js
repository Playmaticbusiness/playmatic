/**
 * Generador de diseño de sonido cinematográfico procedural (15s @ 44.1kHz, 16-bit estéreo WAV)
 * para el Teaser de Playmatic:
 *
 * Acto 1 (0s - 4s): Hum drone subgrave cósmico + zumbido eléctrico/láser de arco con jitter
 * Acto 2 (4s - 8s): Riser creciente, modulación de filtro y barrido de cristal sintético
 * Acto 3 (8s - 12s): Gran impacto / Cinematic Boom Sub-Drop + Shimmer / Chime celestial en la revelación
 * Acto 4 (12s - 15s): Pulso cálido de cola ambiental respirando y fade out suave al silencio
 */

const fs = require("fs");
const path = require("path");

const SAMPLE_RATE = 44100;
const DURATION = 15.0; // 15 segundos exactos
const TOTAL_SAMPLES = Math.floor(SAMPLE_RATE * DURATION);

const left = new Float32Array(TOTAL_SAMPLES);
const right = new Float32Array(TOTAL_SAMPLES);

// Función de ruido blanco
function noise() {
  return Math.random() * 2 - 1;
}

for (let i = 0; i < TOTAL_SAMPLES; i++) {
  const t = i / SAMPLE_RATE;

  let l = 0;
  let r = 0;

  // 1. SUB-DRONE DE FONDO (Espacial, constante con modulación lenta)
  // Onda senoidal de 55Hz (A1) y 110Hz (A2) con pulso binaural
  const droneEnv = Math.min(t / 1.5, 1) * (t > 14.0 ? Math.max(0, (15.0 - t) / 1.0) : 1);
  const dronePulse = 0.85 + 0.15 * Math.sin(2 * Math.PI * 0.25 * t);
  const subL = Math.sin(2 * Math.PI * 55 * t) * 0.25 * droneEnv * dronePulse;
  const subR = Math.sin(2 * Math.PI * 55.4 * t) * 0.25 * droneEnv * dronePulse; // ligero desvío binaural estéreo
  const midDrone = Math.sin(2 * Math.PI * 110 * t + Math.sin(t * 2)) * 0.12 * droneEnv;
  l += subL + midDrone;
  r += subR + midDrone;

  // 2. ESCENA 1: LÁSER & ELECTRIC HUM (0s a 4s)
  // Carga de energía con jitter y chispas
  if (t >= 0.3 && t < 4.5) {
    const laserProg = (t - 0.3) / 3.7; // 0 a 1
    const laserEnv = Math.sin(Math.min(laserProg, 1) * Math.PI * 0.95);
    const jitter = 1 + 0.15 * (Math.random() - 0.5);
    // Frecuencia modulada de láser: asciende de 180Hz a 420Hz
    const laserFreq = (180 + 240 * laserProg) * jitter;
    const laserTone = Math.sin(2 * Math.PI * laserFreq * t) * 0.15 * laserEnv;
    // Chispas de plasma estéreo
    const spark = (Math.random() > 0.96 ? noise() * 0.25 : 0) * laserEnv;
    l += laserTone * 0.7 + spark * 0.9;
    r += laserTone * 0.9 + spark * 0.4;
  }

  // 3. ESCENA 2: RISER & SWELL (4s a 8s)
  // La energía se acumula hacia el flash del segundo 8
  if (t >= 4.0 && t <= 8.0) {
    const riserProg = (t - 4.0) / 4.0; // 0 a 1
    const riserGain = Math.pow(riserProg, 2.5) * 0.35; // aceleración exponencial
    const riserFreq = 120 * Math.pow(8.0, riserProg); // 120Hz sube hasta ~960Hz
    const pitch = 2 * Math.PI * riserFreq * t;
    const riserWave = (Math.sin(pitch) + 0.4 * Math.sin(pitch * 2) + 0.2 * noise()) * riserGain;
    // Panning oscilante que se acelera
    const pan = 0.5 + 0.4 * Math.sin(t * (4 + riserProg * 12));
    l += riserWave * (1 - pan);
    r += riserWave * pan;
  }

  // 4. ESCENA 3: IMPACT BOOM & REVELATION FLASH (8s a 12s)
  if (t >= 8.0) {
    const impactT = t - 8.0;

    // A) Sub-drop / Impacto cinemático (8s - 11s)
    if (impactT < 3.5) {
      const boomEnv = Math.exp(-impactT * 2.2); // caída suave
      // Frecuencia que cae de 140Hz a 35Hz (efecto golpe masivo de cine)
      const boomFreq = 35 + 105 * Math.exp(-impactT * 4.0);
      const boom = Math.sin(2 * Math.PI * boomFreq * impactT) * 0.55 * boomEnv;
      // Golpe transitorio inicial (punch)
      const punch = Math.exp(-impactT * 25.0) * noise() * 0.35;
      l += boom + punch;
      r += boom + punch;
    }

    // B) Shimmer / Chime cristalino en la revelación del logo Playmatic (8s - 12s)
    if (impactT < 4.0) {
      const chimeEnv = Math.exp(-impactT * 1.1) * 0.22;
      // Armónicos brillantes inspirados en acordes mayores espaciales (E maj9: E5, G#5, B5, D#6)
      const c1 = Math.sin(2 * Math.PI * 659.25 * impactT);
      const c2 = Math.sin(2 * Math.PI * 830.61 * impactT);
      const c3 = Math.sin(2 * Math.PI * 987.77 * impactT);
      const c4 = Math.sin(2 * Math.PI * 1244.5 * impactT);
      const chimeL = (c1 + c3) * chimeEnv;
      const chimeR = (c2 + c4) * chimeEnv;
      l += chimeL;
      r += chimeR;
    }
  }

  // 5. ESCENA 4: CALL TO ACTION & RESPIRO AMBIENTAL (12s a 15s)
  if (t >= 11.5) {
    const ctaT = t - 11.5;
    const ctaEnv = Math.sin(Math.min(ctaT / 1.5, 1) * Math.PI * 0.5) * Math.max(0, (15.0 - t) / 3.5);
    // Pulso cálido de 220Hz (A3) y 330Hz (E4) respirando suavemente
    const pulseMod = 0.5 + 0.5 * Math.sin(2 * Math.PI * 0.5 * ctaT);
    const pad = (Math.sin(2 * Math.PI * 220 * t) + 0.5 * Math.sin(2 * Math.PI * 330 * t)) * 0.08 * ctaEnv * pulseMod;
    l += pad;
    r += pad;
  }

  // Soft Limiter / Saturation para calidez y evitar clipping
  left[i] = Math.tanh(l * 1.25);
  right[i] = Math.tanh(r * 1.25);
}

// Generación de cabecera WAV 16-bit estéreo
function createWavBuffer(leftChannel, rightChannel, sampleRate) {
  const numChannels = 2;
  const bytesPerSample = 2;
  const blockAlign = numChannels * bytesPerSample;
  const byteRate = sampleRate * blockAlign;
  const dataSize = leftChannel.length * blockAlign;
  const buffer = Buffer.alloc(44 + dataSize);

  // RIFF Chunk
  buffer.write("RIFF", 0);
  buffer.writeUInt32LE(36 + dataSize, 4);
  buffer.write("WAVE", 8);

  // fmt subchunk
  buffer.write("fmt ", 12);
  buffer.writeUInt32LE(16, 16); // SubChunk1Size (PCM = 16)
  buffer.writeUInt16LE(1, 20); // AudioFormat (1 = PCM)
  buffer.writeUInt16LE(numChannels, 22);
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(byteRate, 28);
  buffer.writeUInt16LE(blockAlign, 32);
  buffer.writeUInt16LE(16, 34); // BitsPerSample

  // data subchunk
  buffer.write("data", 36);
  buffer.writeUInt32LE(dataSize, 40);

  let offset = 44;
  for (let i = 0; i < leftChannel.length; i++) {
    // Escalar float [-1.0, 1.0] a int16 [-32768, 32767]
    const sL = Math.max(-1, Math.min(1, leftChannel[i]));
    const sR = Math.max(-1, Math.min(1, rightChannel[i]));
    buffer.writeInt16LE(Math.round(sL * 32767), offset);
    buffer.writeInt16LE(Math.round(sR * 32767), offset + 2);
    offset += 4;
  }

  return buffer;
}

const wavBuffer = createWavBuffer(left, right, SAMPLE_RATE);

const OUT_DIR = path.resolve(__dirname, "..", "assets");
if (!fs.existsSync(OUT_DIR)) fs.mkdirSync(OUT_DIR, { recursive: true });
const OUT_FILE = path.join(OUT_DIR, "teaser-soundtrack.wav");
fs.writeFileSync(OUT_FILE, wavBuffer);

// Copiar también a animacion-teaser/assets si existe
const TEASER_DIR = path.resolve(__dirname, "..", "animacion-teaser", "assets");
if (fs.existsSync(path.dirname(TEASER_DIR))) {
  if (!fs.existsSync(TEASER_DIR)) fs.mkdirSync(TEASER_DIR, { recursive: true });
  fs.writeFileSync(path.join(TEASER_DIR, "teaser-soundtrack.wav"), wavBuffer);
}

console.log(`Audio procedural generado con éxito: ${OUT_FILE} (${(wavBuffer.length / 1024 / 1024).toFixed(2)} MB)`);
