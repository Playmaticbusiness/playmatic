import React, { useMemo } from "react";
import {
  AbsoluteFill,
  Audio,
  Easing,
  interpolate,
  random,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { getLength, getPointAtLength } from "@remotion/paths";
import { z } from "zod";
import { zColor } from "@remotion/zod-types";
import { LOGO_GLYPHS, LOGO_VIEWBOX } from "./logoPath";

/* ============================================================================
 * PARÁMETROS EDITABLES (también editables en vivo desde Remotion Studio)
 * ========================================================================== */
export const teaserSchema = z.object({
  /** Color principal de la luz / láser / glow */
  glowColor: zColor(),
  /** Color secundario (degradados, destellos fantasma) */
  accentColor: zColor(),
  /** Color final corporativo del logotipo */
  logoColor: zColor(),
  /** Velocidad del trazo de luz (1 = normal, 2 = el doble de rápido) */
  traceSpeed: z.number().min(0.5).max(3).step(0.05),
  /** Intensidad global del glow (0 – 2) */
  glowIntensity: z.number().min(0).max(2).step(0.05),
  tagline: z.string(),
  ctaText: z.string(),
  url: z.string(),
  particleCount: z.number().int().min(0).max(300),
  /** viewBox del SVG del logo */
  logoViewBox: z.string(),
  /** Un string "d" por glifo/pieza. El orden define el orden del trazado. */
  logoGlyphs: z.array(z.string()),
});

export type TeaserProps = z.infer<typeof teaserSchema>;

export const teaserDefaults: TeaserProps = {
  glowColor: "#00E5FF",
  accentColor: "#7B5CFF",
  logoColor: "#FFFFFF",
  traceSpeed: 1,
  glowIntensity: 1,
  tagline: "DEJA QUE EL TIEMPO TRABAJE POR TI",
  ctaText: "PRÓXIMAMENTE",
  url: "playmatic.es",
  particleCount: 110,
  logoViewBox: LOGO_VIEWBOX,
  logoGlyphs: LOGO_GLYPHS,
};

/* ============================================================================
 * LÍNEA DE TIEMPO (segundos) Y CURVAS
 * ========================================================================== */
const T = { s1: 0, s2: 4, s3: 8, s4: 12, end: 15 };

const EASE_CINE = Easing.bezier(0.65, 0, 0.35, 1); // in-out cinematográfico
const EASE_TRACE = Easing.bezier(0.45, 0.05, 0.25, 1); // trazo: arranque suave, final largo
const EASE_OUT_EXPO = Easing.bezier(0.16, 1, 0.3, 1);
const EASE_IN_EXPO = Easing.bezier(0.7, 0, 0.84, 0);

const FONT = '"Bahnschrift", "Segoe UI", "DIN Alternate", "Helvetica Neue", Arial, sans-serif';

const mix = (c: string, a: number) =>
  `color-mix(in srgb, ${c} ${Math.max(0, Math.min(1, a)) * 100}%, transparent)`;

/* ============================================================================
 * COMPONENTE PRINCIPAL
 * ========================================================================== */
export const PlaymaticTeaser: React.FC<TeaserProps> = (props) => {
  const {
    glowColor,
    accentColor,
    logoColor,
    traceSpeed,
    glowIntensity,
    tagline,
    ctaText,
    url,
    particleCount,
    logoViewBox,
    logoGlyphs,
  } = props;

  const frame = useCurrentFrame();
  const { fps, width: W, height: H } = useVideoConfig();
  const s = (sec: number) => sec * fps;
  const ip = (
    f: number,
    i: [number, number],
    o: [number, number],
    easing?: (t: number) => number
  ) =>
    interpolate(f, i, o, {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing,
    });

  const u = Math.min(W, H) / 1080; // unidad responsive
  const vertical = H > W;

  /* ---------- Geometría del logo ---------- */
  const [, , vbW, vbH] = logoViewBox.split(/[\s,]+/).map(Number);
  const logoW = W * (vertical ? 0.86 : 0.62);
  const logoH = (logoW * vbH) / vbW;
  const cx = W / 2;
  const cy = H * (vertical ? 0.45 : 0.46);

  const glyphs = useMemo(
    () =>
      logoGlyphs.map((g) => {
        const t = g.trim();
        const subs = t.startsWith("M") ? t.match(/M[^M]+/g) ?? [t] : [t];
        const parts = subs.map((d) => ({ d: d.trim(), len: getLength(d.trim()) }));
        const outer = parts.reduce((a, b) => (b.len > a.len ? b : a));
        return { d: t, parts, outer };
      }),
    [logoGlyphs]
  );

  /* ---------- Escena 1: trazado de luz ---------- */
  const N = glyphs.length;
  const traceStart = s(0.35);
  const traceWindow = s(3.4) / traceSpeed;
  const glyphDur = N > 1 ? traceWindow * 0.34 : traceWindow;
  const stagger = N > 1 ? (traceWindow - glyphDur) / (N - 1) : 0;
  const glyphP = (i: number) =>
    ip(frame, [traceStart + i * stagger, traceStart + i * stagger + glyphDur], [0, 1], EASE_TRACE);

  const strokeAlpha =
    ip(frame, [s(T.s2), s(T.s2 + 1.5)], [1, 0.45], EASE_CINE) *
    ip(frame, [s(T.s3 - 0.1), s(T.s3 + 0.2)], [1, 0]);

  /* ---------- Escena 2: relleno desde el centro ---------- */
  const fillP = ip(frame, [s(T.s2), s(T.s3 - 0.4)], [0, 1], EASE_CINE);
  const fillR = fillP * vbW * 0.62;
  const charge = ip(frame, [s(T.s3 - 0.9), s(T.s3)], [0, 1], Easing.in(Easing.cubic));
  const fillAlpha = ip(frame, [s(T.s3), s(T.s3 + 0.4)], [1, 0]);
  const sheenX = ip(frame, [s(T.s2 + 1), s(T.s3 - 0.2)], [-0.3, 1.3], EASE_CINE) * vbW;

  /* ---------- Escena 3: flash + revelado ---------- */
  const flashIn = ip(frame, [s(T.s3 - 0.15), s(T.s3)], [0, 1], EASE_IN_EXPO);
  const flashOut = ip(frame, [s(T.s3), s(T.s3 + 0.9)], [1, 0], EASE_OUT_EXPO);
  const flash = frame < s(T.s3) ? flashIn : flashOut;
  const flareA =
    frame < s(T.s3)
      ? charge * 0.6
      : ip(frame, [s(T.s3), s(T.s3 + 1.8)], [1, 0], Easing.out(Easing.cubic));
  const finalAlpha = ip(frame, [s(T.s3 - 0.05), s(T.s3 + 0.05)], [0, 1]);
  const shock = ip(frame, [s(T.s3), s(T.s3 + 1.3)], [0, 1], EASE_OUT_EXPO);

  /* ---------- Cámara ---------- */
  const impact = spring({
    frame: frame - s(T.s3),
    fps,
    config: { damping: 11, stiffness: 70, mass: 0.9 },
  });
  let camScale: number, rotY: number, rotX: number;
  if (frame < s(T.s3)) {
    camScale =
      ip(frame, [0, s(T.s2)], [0.94, 1], EASE_CINE) *
      ip(frame, [s(T.s2), s(T.s3)], [1, 1.12], EASE_CINE);
    rotY =
      ip(frame, [0, s(T.s2)], [-9, -6], EASE_CINE) +
      ip(frame, [s(T.s2), s(T.s3)], [0, 15], EASE_CINE);
    rotX = ip(frame, [s(T.s2), s(T.s3)], [5, -3], EASE_CINE);
  } else {
    camScale =
      interpolate(impact, [0, 1], [1.16, 1]) *
      ip(frame, [s(T.s4), s(T.end)], [1, 1.035], EASE_CINE);
    rotY = interpolate(impact, [0, 1], [4, 0]);
    rotX = interpolate(impact, [0, 1], [-2, 0]);
  }

  /* ---------- Glow de fondo (respira en escena 4) ---------- */
  const breathe = 0.5 + 0.5 * Math.sin(((frame - s(T.s4)) / fps) * Math.PI);
  const backGlow =
    (ip(frame, [s(T.s2), s(T.s3)], [0.05, 0.35]) +
      ip(frame, [s(T.s3), s(T.s3 + 0.3)], [0, 0.45]) -
      ip(frame, [s(T.s3 + 0.3), s(T.s4)], [0, 0.25]) +
      (frame > s(T.s4) ? breathe * 0.18 * ip(frame, [s(T.s4), s(T.s4 + 1)], [0, 1]) : 0)) *
    glowIntensity;

  /* ---------- Textos ---------- */
  const lineP = ip(frame, [s(T.s3 + 0.6), s(T.s3 + 1.6)], [0, 1], EASE_OUT_EXPO);
  const tagP = ip(frame, [s(T.s3 + 1), s(T.s3 + 2.8)], [0, 1], EASE_OUT_EXPO);
  const ctaP = spring({ frame: frame - s(T.s4 + 0.1), fps, config: { damping: 200 }, durationInFrames: s(1.2) });
  const urlP = spring({ frame: frame - s(T.s4 + 0.45), fps, config: { damping: 200 }, durationInFrames: s(1.2) });
  const urlSheen = ip(frame, [s(T.s4 + 1.2), s(T.s4 + 2.4)], [120, -20], EASE_CINE);

  const endFade = ip(frame, [s(T.end - 0.6), s(T.end)], [1, 0], Easing.in(Easing.quad));
  const introFade = ip(frame, [0, s(1)], [0, 1]);

  const svgStyle: React.CSSProperties = {
    position: "absolute",
    left: cx - logoW / 2,
    top: cy - logoH / 2,
    width: logoW,
    height: logoH,
    overflow: "visible",
  };

  return (
    <AbsoluteFill style={{ backgroundColor: "#020206", fontFamily: FONT, overflow: "hidden" }}>
      <Audio src={staticFile("teaser-soundtrack.wav")} volume={1} />
      <AbsoluteFill style={{ opacity: endFade * introFade }}>
        <Atmosphere glowColor={glowColor} accentColor={accentColor} frame={frame} fps={fps} W={W} H={H} u={u} />

        {/* Glow trasero */}
        <div
          style={{
            position: "absolute",
            left: cx - logoW * 0.75,
            top: cy - logoW * 0.32,
            width: logoW * 1.5,
            height: logoW * 0.64,
            background: `radial-gradient(ellipse at center, ${mix(glowColor, 0.55)} 0%, ${mix(accentColor, 0.25)} 35%, transparent 70%)`,
            opacity: Math.max(0, backGlow),
          }}
        />

        <Particles
          count={particleCount}
          frame={frame}
          fps={fps}
          W={W}
          H={H}
          u={u}
          cx={cx}
          cy={cy}
          rotY={rotY}
          glowColor={glowColor}
          burstStart={s(T.s3)}
        />

        {/* ======== CÁMARA 3D ======== */}
        <AbsoluteFill style={{ perspective: 1400 * u, perspectiveOrigin: `${cx}px ${cy}px` }}>
          <AbsoluteFill
            style={{
              transformOrigin: `${cx}px ${cy}px`,
              transform: `scale(${camScale}) rotateY(${rotY}deg) rotateX(${rotX}deg)`,
            }}
          >
            <svg viewBox={logoViewBox} style={svgStyle}>
              <defs>
                <filter id="glow" filterUnits="userSpaceOnUse" x={-60} y={-60} width={vbW + 120} height={vbH + 120}>
                  <feGaussianBlur stdDeviation={2.2} result="b" />
                  <feMerge>
                    <feMergeNode in="b" />
                    <feMergeNode in="b" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
                <filter id="bigGlow" filterUnits="userSpaceOnUse" x={-120} y={-120} width={vbW + 240} height={vbH + 240}>
                  <feGaussianBlur stdDeviation={9} />
                </filter>
                <clipPath id="logoClip">
                  {glyphs.map((g, i) => (
                    <path key={i} d={g.d} clipRule="evenodd" />
                  ))}
                </clipPath>
                <radialGradient id="fillMaskGrad">
                  <stop offset="0" stopColor="#fff" />
                  <stop offset="0.8" stopColor="#fff" />
                  <stop offset="1" stopColor="#000" />
                </radialGradient>
                <mask id="fillMask" maskUnits="userSpaceOnUse" x={-50} y={-50} width={vbW + 100} height={vbH + 100}>
                  <circle cx={vbW / 2} cy={vbH / 2} r={Math.max(0.01, fillR)} fill="url(#fillMaskGrad)" />
                </mask>
                <linearGradient id="metal" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0" stopColor="#ffffff" />
                  <stop offset="0.35" stopColor={glowColor} />
                  <stop offset="0.7" stopColor={accentColor} />
                  <stop offset="1" stopColor="#1a1040" />
                </linearGradient>
                <linearGradient id="sheen" gradientUnits="userSpaceOnUse" x1={sheenX - 60} y1={0} x2={sheenX + 60} y2={vbH}>
                  <stop offset="0" stopColor="#fff" stopOpacity={0} />
                  <stop offset="0.5" stopColor="#fff" stopOpacity={0.85} />
                  <stop offset="1" stopColor="#fff" stopOpacity={0} />
                </linearGradient>
              </defs>

              {/* --- Escena 2: relleno metálico/neón desde el centro --- */}
              {fillAlpha > 0 && fillP > 0 && (
                <g opacity={fillAlpha}>
                  <g mask="url(#fillMask)" filter="url(#bigGlow)" opacity={(0.55 + charge * 0.45) * glowIntensity}>
                    {glyphs.map((g, i) => (
                      <path key={i} d={g.d} fill={glowColor} fillRule="evenodd" />
                    ))}
                  </g>
                  <g mask="url(#fillMask)">
                    {glyphs.map((g, i) => (
                      <path key={i} d={g.d} fill="url(#metal)" fillRule="evenodd" />
                    ))}
                    <rect x={0} y={0} width={vbW} height={vbH} fill="url(#sheen)" clipPath="url(#logoClip)" />
                    <rect x={0} y={0} width={vbW} height={vbH} fill="#fff" opacity={charge * 0.8} clipPath="url(#logoClip)" />
                  </g>
                  {/* Frente de energía que se expande */}
                  <g clipPath="url(#logoClip)" opacity={Math.sin(fillP * Math.PI)}>
                    <circle
                      cx={vbW / 2}
                      cy={vbH / 2}
                      r={Math.max(0.01, fillR * 0.9)}
                      fill="none"
                      stroke="#fff"
                      strokeWidth={5}
                      filter="url(#glow)"
                    />
                  </g>
                </g>
              )}

              {/* --- Escena 1: contornos de luz --- */}
              {strokeAlpha > 0 && (
                <g filter="url(#glow)" opacity={strokeAlpha}>
                  {glyphs.map((g, i) =>
                    g.parts.map((p, j) => (
                      <path
                        key={`${i}-${j}`}
                        d={p.d}
                        fill="none"
                        stroke={glowColor}
                        strokeWidth={1.3}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        pathLength={1}
                        strokeDasharray="1 1"
                        strokeDashoffset={1 - glyphP(i)}
                      />
                    ))
                  )}
                </g>
              )}

              {/* --- Cabezales láser + chispas --- */}
              {glyphs.map((g, i) => {
                const p = glyphP(i);
                if (p <= 0 || p >= 1) return null;
                const intensity = Math.sin(p * Math.PI) ** 0.6;
                const pt = getPointAtLength(g.outer.d, g.outer.len * p);
                const K = 12;
                return (
                  <g key={`h${i}`}>
                    {Array.from({ length: K }).map((_, k) => {
                      const pk = p - (k + 1) * 0.022;
                      if (pk <= 0) return null;
                      const sp = getPointAtLength(g.outer.d, g.outer.len * pk);
                      const age = (k + 1) * 3;
                      const ang = random(`sa-${i}-${k}`) * Math.PI * 2;
                      const vel = 0.25 + random(`sv-${i}-${k}`) * 0.55;
                      const x = sp.x + Math.cos(ang) * vel * age;
                      const y = sp.y + Math.sin(ang) * vel * age + 0.012 * age * age;
                      const life = 1 - k / K;
                      return (
                        <circle
                          key={k}
                          cx={x}
                          cy={y}
                          r={0.35 + life * 0.9}
                          fill={k % 3 === 0 ? "#fff" : glowColor}
                          opacity={life * intensity}
                        />
                      );
                    })}
                    <g opacity={intensity} filter="url(#glow)">
                      <circle cx={pt.x} cy={pt.y} r={7} fill={glowColor} opacity={0.35} />
                      <ellipse cx={pt.x} cy={pt.y} rx={34} ry={0.55} fill="#fff" opacity={0.75} />
                      <ellipse cx={pt.x} cy={pt.y} rx={0.55} ry={14} fill="#fff" opacity={0.55} />
                      <circle cx={pt.x} cy={pt.y} r={2.2} fill="#fff" />
                    </g>
                  </g>
                );
              })}

              {/* --- Escena 3/4: logo final con color corporativo --- */}
              {finalAlpha > 0 && (
                <g opacity={finalAlpha}>
                  <g filter="url(#bigGlow)" opacity={(0.35 + breathe * 0.15) * glowIntensity}>
                    {glyphs.map((g, i) => (
                      <path key={i} d={g.d} fill={glowColor} fillRule="evenodd" />
                    ))}
                  </g>
                  {glyphs.map((g, i) => (
                    <path key={i} d={g.d} fill={logoColor} fillRule="evenodd" />
                  ))}
                </g>
              )}
            </svg>
          </AbsoluteFill>
        </AbsoluteFill>

        {/* ======== LENS FLARE + ONDA DE CHOQUE ======== */}
        <LensFlare
          cx={cx}
          cy={cy}
          W={W}
          u={u}
          a={flareA * glowIntensity}
          shock={shock}
          glowColor={glowColor}
          accentColor={accentColor}
        />

        {/* ======== TAGLINE ======== */}
        <div
          style={{
            position: "absolute",
            left: cx - (logoW * (vertical ? 0.6 : 0.4) * lineP) / 2,
            top: cy + logoH / 2 + (vertical ? 36 : 48) * u,
            width: logoW * (vertical ? 0.6 : 0.4) * lineP,
            height: Math.max(1, 1.5 * u),
            background: `linear-gradient(90deg, transparent, ${glowColor}, transparent)`,
            opacity: lineP,
          }}
        />
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: cy + logoH / 2 + (vertical ? 56 : 78) * u,
            textAlign: "center",
            color: "#fff",
            fontSize: (vertical ? 23 : 30) * u,
            fontWeight: 300,
            letterSpacing: `${interpolate(tagP, [0, 1], [0.08, vertical ? 0.28 : 0.55])}em`,
            paddingLeft: `${interpolate(tagP, [0, 1], [0.08, vertical ? 0.28 : 0.55])}em`,
            opacity: tagP,
            filter: `blur(${(1 - tagP) * 10 * u}px)`,
            textShadow: `0 0 ${18 * u}px ${mix(glowColor, 0.6)}`,
            whiteSpace: "nowrap",
          }}
        >
          {tagline}
        </div>

        {/* ======== CTA / CIERRE ======== */}
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: H * (vertical ? 0.7 : 0.78),
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 14 * u,
          }}
        >
          <div
            style={{
              fontSize: 20 * u,
              letterSpacing: "0.5em",
              paddingLeft: "0.5em",
              color: glowColor,
              fontWeight: 600,
              opacity: ctaP,
              transform: `translateY(${(1 - ctaP) * 20 * u}px)`,
            }}
          >
            {ctaText}
          </div>
          <div
            style={{
              fontSize: 34 * u,
              fontWeight: 500,
              letterSpacing: "0.12em",
              opacity: urlP,
              transform: `translateY(${(1 - urlP) * 24 * u}px)`,
              background: `linear-gradient(100deg, #fff 0%, #fff 40%, ${glowColor} 50%, #fff 60%, #fff 100%)`,
              backgroundSize: "300% 100%",
              backgroundPosition: `${urlSheen}% 0`,
              WebkitBackgroundClip: "text",
              color: "transparent",
            }}
          >
            {url}
          </div>
        </div>

        {/* ======== FLASH ======== */}
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at ${cx}px ${cy}px, #ffffff 0%, ${mix("#e8fbff", 0.95)} 40%, ${mix(glowColor, 0.7)} 100%)`,
            opacity: flash * 0.95,
          }}
        />
      </AbsoluteFill>

      {/* Viñeta + grano (siempre encima) */}
      <AbsoluteFill
        style={{
          background: "radial-gradient(ellipse at center, transparent 45%, rgba(0,0,0,0.85) 100%)",
          pointerEvents: "none",
        }}
      />
      <Grain frame={frame} />
    </AbsoluteFill>
  );
};

/* ============================================================================
 * SUBCOMPONENTES
 * ========================================================================== */

/** Neblina volumétrica que deriva lentamente */
const Atmosphere: React.FC<{
  glowColor: string;
  accentColor: string;
  frame: number;
  fps: number;
  W: number;
  H: number;
  u: number;
}> = ({ glowColor, accentColor, frame, fps, W, H, u }) => {
  const t = frame / fps;
  const blob = (x: number, y: number, size: number, color: string, a: number, sp: number, ph: number) => (
    <div
      style={{
        position: "absolute",
        left: x * W + Math.sin(t * sp + ph) * 120 * u - size / 2,
        top: y * H + Math.cos(t * sp * 0.8 + ph) * 60 * u - size / 2,
        width: size,
        height: size * 0.6,
        borderRadius: "50%",
        background: `radial-gradient(ellipse at center, ${mix(color, a)} 0%, transparent 70%)`,
      }}
    />
  );
  const m = Math.max(W, H);
  return (
    <AbsoluteFill>
      {blob(0.25, 0.35, m * 0.9, accentColor, 0.16, 0.18, 0)}
      {blob(0.75, 0.6, m * 1.0, glowColor, 0.1, 0.14, 2)}
      {blob(0.5, 0.9, m * 0.8, accentColor, 0.1, 0.2, 4)}
      {blob(0.5, 0.15, m * 0.7, glowColor, 0.06, 0.12, 1)}
    </AbsoluteFill>
  );
};

/** Partículas en 3 profundidades con paralaje y explosión radial en el flash */
const Particles: React.FC<{
  count: number;
  frame: number;
  fps: number;
  W: number;
  H: number;
  u: number;
  cx: number;
  cy: number;
  rotY: number;
  glowColor: string;
  burstStart: number;
}> = ({ count, frame, fps, W, H, u, cx, cy, rotY, glowColor, burstStart }) => {
  const parts = useMemo(
    () =>
      Array.from({ length: count }, (_, i) => ({
        x: random(`px-${i}`),
        y: random(`py-${i}`),
        z: 0.25 + 0.75 * random(`pz-${i}`),
        s: random(`ps-${i}`),
        ph: random(`pp-${i}`) * Math.PI * 2,
        sp: 0.3 + random(`pv-${i}`) * 0.7,
      })),
    [count]
  );
  const burst = interpolate(frame, [burstStart, burstStart + fps * 2.2], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_OUT_EXPO,
  });
  const boost = interpolate(frame, [burstStart, burstStart + fps * 0.2, burstStart + fps * 2], [1, 2.2, 1.2], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill>
      {parts.map((p, i) => {
        const t = frame / fps;
        let x = p.x * W + Math.sin(t * 0.5 * p.sp + p.ph) * 30 * u * p.z - rotY * p.z * 10 * u;
        let y = (((p.y * H - frame * 0.45 * p.sp * p.z * u) % H) + H) % H;
        const dx = x - cx;
        const dy = y - cy;
        const dist = Math.hypot(dx, dy) || 1;
        x += (dx / dist) * burst * 260 * u * p.z;
        y += (dy / dist) * burst * 260 * u * p.z;
        const bokeh = p.s > 0.93;
        const size = (bokeh ? 26 + p.s * 30 : 2 + p.s * 5) * p.z * u;
        const tw = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * 2.2 * p.sp + p.ph));
        const op = Math.min(1, tw * p.z * (bokeh ? 0.25 : 0.85) * boost);
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: x - size,
              top: y - size,
              width: size * 2,
              height: size * 2,
              borderRadius: "50%",
              background: `radial-gradient(circle, ${bokeh ? mix(glowColor, 0.5) : "#fff"} 0%, ${mix(glowColor, bokeh ? 0.2 : 0.6)} 25%, transparent 70%)`,
              opacity: op,
            }}
          />
        );
      })}
    </AbsoluteFill>
  );
};

/** Destello anamórfico, bloom central, reflejos fantasma y onda expansiva */
const LensFlare: React.FC<{
  cx: number;
  cy: number;
  W: number;
  u: number;
  a: number;
  shock: number;
  glowColor: string;
  accentColor: string;
}> = ({ cx, cy, W, u, a, shock, glowColor, accentColor }) => {
  if (a <= 0.001 && (shock <= 0 || shock >= 1)) return null;
  const streakW = W * (0.9 + a * 1.1);
  const ghosts = [
    { t: 0.35, r: 70, c: accentColor, o: 0.25 },
    { t: 0.6, r: 30, c: glowColor, o: 0.35 },
    { t: 0.85, r: 120, c: glowColor, o: 0.12 },
    { t: -0.4, r: 50, c: accentColor, o: 0.2 },
  ];
  const gx = W * 0.32;
  const gy = W * 0.12;
  return (
    <AbsoluteFill style={{ mixBlendMode: "screen", pointerEvents: "none" }}>
      {/* Bloom */}
      <div
        style={{
          position: "absolute",
          left: cx - 450 * u,
          top: cy - 450 * u,
          width: 900 * u,
          height: 900 * u,
          borderRadius: "50%",
          background: `radial-gradient(circle, rgba(255,255,255,0.9) 0%, ${mix(glowColor, 0.45)} 18%, transparent 60%)`,
          opacity: a,
        }}
      />
      {/* Streak anamórfico */}
      <div
        style={{
          position: "absolute",
          left: cx - streakW / 2,
          top: cy - 3 * u,
          width: streakW,
          height: 6 * u,
          background: `linear-gradient(90deg, transparent, ${glowColor} 30%, #fff 50%, ${glowColor} 70%, transparent)`,
          opacity: a,
          filter: `blur(${1.5 * u}px)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: cx - streakW * 0.4,
          top: cy - 40 * u,
          width: streakW * 0.8,
          height: 80 * u,
          borderRadius: "50%",
          background: `radial-gradient(ellipse, ${mix(glowColor, 0.35)} 0%, transparent 70%)`,
          opacity: a,
        }}
      />
      {/* Reflejos fantasma */}
      {ghosts.map((g, i) => (
        <div
          key={i}
          style={{
            position: "absolute",
            left: cx + gx * g.t - g.r * u,
            top: cy + gy * g.t - g.r * u,
            width: g.r * 2 * u,
            height: g.r * 2 * u,
            borderRadius: "50%",
            background: `radial-gradient(circle, ${mix(g.c, 0.1)} 40%, ${mix(g.c, 0.6)} 68%, transparent 72%)`,
            opacity: a * g.o * 2,
          }}
        />
      ))}
      {/* Onda expansiva */}
      {shock > 0 && shock < 1 && (
        <div
          style={{
            position: "absolute",
            left: cx - (W * 0.7 * shock),
            top: cy - (W * 0.7 * shock) * 0.45,
            width: W * 1.4 * shock,
            height: W * 1.4 * shock * 0.45,
            borderRadius: "50%",
            border: `${2 * u}px solid ${glowColor}`,
            boxShadow: `0 0 ${30 * u}px ${glowColor}, inset 0 0 ${30 * u}px ${mix(glowColor, 0.5)}`,
            opacity: (1 - shock) * 0.8,
          }}
        />
      )}
    </AbsoluteFill>
  );
};

/** Grano de película animado */
const Grain: React.FC<{ frame: number }> = ({ frame }) => (
  <AbsoluteFill style={{ opacity: 0.06, mixBlendMode: "overlay", pointerEvents: "none" }}>
    <svg width="100%" height="100%">
      <filter id="grain">
        <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves={2} seed={frame % 24} />
        <feColorMatrix type="saturate" values="0" />
      </filter>
      <rect width="100%" height="100%" filter="url(#grain)" />
    </svg>
  </AbsoluteFill>
);
