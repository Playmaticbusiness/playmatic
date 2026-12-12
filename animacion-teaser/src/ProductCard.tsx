import React from "react";
import {
  AbsoluteFill,
  Easing,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

const FONT =
  '"Segoe UI", "Inter", "Helvetica Neue", Arial, system-ui, sans-serif';

const ACCENT_A = "#7c5cff";
const ACCENT_B = "#00d4ff";

// ---------- Fondo animado ----------
const Background: React.FC = () => {
  const frame = useCurrentFrame();
  const orb = (
    x: number,
    y: number,
    size: number,
    color: string,
    speed: number,
    phase: number
  ) => (
    <div
      style={{
        position: "absolute",
        left: x + Math.sin(frame / speed + phase) * 60,
        top: y + Math.cos(frame / speed + phase) * 40,
        width: size,
        height: size,
        borderRadius: "50%",
        background: color,
        filter: "blur(120px)",
        opacity: 0.55,
      }}
    />
  );

  return (
    <AbsoluteFill
      style={{
        background:
          "radial-gradient(ellipse at 50% 40%, #1a1440 0%, #0b0a1a 55%, #05050c 100%)",
        overflow: "hidden",
      }}
    >
      {orb(150, 100, 600, ACCENT_A, 40, 0)}
      {orb(1250, 500, 650, ACCENT_B, 50, 2)}
      {orb(700, 750, 500, "#ff4fa3", 45, 4)}
      {/* Rejilla sutil */}
      <AbsoluteFill
        style={{
          backgroundImage:
            "linear-gradient(rgba(255,255,255,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.03) 1px, transparent 1px)",
          backgroundSize: "80px 80px",
          transform: `translateY(${(frame * 0.4) % 80}px)`,
        }}
      />
    </AbsoluteFill>
  );
};

// ---------- Texto palabra a palabra ----------
const WordReveal: React.FC<{
  text: string;
  start: number;
  stagger?: number;
  style?: React.CSSProperties;
}> = ({ text, start, stagger = 4, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: "0 0.28em", ...style }}>
      {text.split(" ").map((word, i) => {
        const s = spring({
          frame: frame - start - i * stagger,
          fps,
          config: { damping: 14, stiffness: 120 },
        });
        return (
          <span key={i} style={{ overflow: "hidden", display: "inline-block" }}>
            <span
              style={{
                display: "inline-block",
                transform: `translateY(${interpolate(s, [0, 1], [110, 0])}%)`,
                opacity: s,
              }}
            >
              {word}
            </span>
          </span>
        );
      })}
    </div>
  );
};

// ---------- Visual del producto (CSS puro) ----------
const ProductVisual: React.FC<{ enter: number }> = ({ enter }) => {
  const frame = useCurrentFrame();
  const float = Math.sin(frame / 18) * 12;
  const rotate = interpolate(enter, [0, 1], [-25, 0]) + Math.sin(frame / 30) * 4;

  return (
    <div
      style={{
        width: 560,
        height: "100%",
        position: "relative",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background:
          "linear-gradient(160deg, rgba(124,92,255,0.25), rgba(0,212,255,0.12))",
        borderRight: "1px solid rgba(255,255,255,0.08)",
        overflow: "hidden",
      }}
    >
      {/* Halo */}
      <div
        style={{
          position: "absolute",
          width: 420,
          height: 420,
          borderRadius: "50%",
          background: `conic-gradient(from ${frame * 2}deg, ${ACCENT_A}, ${ACCENT_B}, #ff4fa3, ${ACCENT_A})`,
          filter: "blur(60px)",
          opacity: 0.6 * enter,
        }}
      />
      {/* Producto: auriculares estilizados */}
      <div
        style={{
          position: "relative",
          transform: `translateY(${float}px) rotate(${rotate}deg) scale(${interpolate(enter, [0, 1], [0.6, 1])})`,
          opacity: enter,
        }}
      >
        {/* Diadema */}
        <div
          style={{
            width: 300,
            height: 300,
            borderRadius: "50%",
            border: "28px solid transparent",
            borderTopColor: "#e9e6ff",
            borderLeftColor: "#e9e6ff",
            borderRightColor: "#e9e6ff",
            transform: "rotate(0deg)",
            boxShadow: "0 -10px 30px rgba(255,255,255,0.15)",
          }}
        />
        {[-1, 1].map((side) => (
          <div
            key={side}
            style={{
              position: "absolute",
              top: 170,
              left: side === -1 ? -30 : 210,
              width: 120,
              height: 170,
              borderRadius: 60,
              background: `linear-gradient(145deg, #ffffff 0%, #cfc8ff 35%, ${ACCENT_A} 100%)`,
              boxShadow:
                "inset -12px -16px 30px rgba(40,20,120,0.45), inset 10px 10px 20px rgba(255,255,255,0.8), 0 30px 60px rgba(0,0,0,0.5)",
            }}
          >
            <div
              style={{
                position: "absolute",
                inset: 26,
                borderRadius: 40,
                background: `linear-gradient(180deg, ${ACCENT_B}, ${ACCENT_A})`,
                opacity: 0.85,
              }}
            />
          </div>
        ))}
      </div>
      {/* Sombra */}
      <div
        style={{
          position: "absolute",
          bottom: 90,
          width: 300 - float * 4,
          height: 30,
          borderRadius: "50%",
          background: "rgba(0,0,0,0.45)",
          filter: "blur(14px)",
          opacity: enter,
        }}
      />
    </div>
  );
};

// ---------- Composición principal ----------
export const ProductCard: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  // Entrada suave de la tarjeta
  const cardIn = spring({ frame, fps, config: { damping: 18, stiffness: 80, mass: 1.1 } });
  const cardY = interpolate(cardIn, [0, 1], [220, 0]);
  const cardRotX = interpolate(cardIn, [0, 1], [18, 0]);
  const cardScale = interpolate(cardIn, [0, 1], [0.88, 1]);
  const idleTilt = Math.sin(frame / 40) * 2;

  // Salida suave en los últimos 12 frames
  const fadeOut = interpolate(frame, [durationInFrames - 12, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const productIn = spring({ frame: frame - 10, fps, config: { damping: 12, stiffness: 90 } });

  const fade = (start: number, len = 15) =>
    interpolate(frame, [start, start + len], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: Easing.out(Easing.cubic),
    });

  // Contador de precio
  const priceProgress = interpolate(frame, [55, 85], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.exp),
  });
  const price = Math.round(199 * priceProgress);

  // Botón
  const btnIn = spring({ frame: frame - 75, fps, config: { damping: 10, stiffness: 140 } });
  const shimmerX = interpolate(frame, [95, 125], [-150, 450], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const pulse = 1 + Math.max(0, Math.sin((frame - 100) / 6)) * 0.03 * (frame > 100 ? 1 : 0);

  // Estrellas
  const stars = [0, 1, 2, 3, 4];

  return (
    <AbsoluteFill style={{ fontFamily: FONT, opacity: fadeOut }}>
      <Background />
      <AbsoluteFill
        style={{ justifyContent: "center", alignItems: "center", perspective: 1600 }}
      >
        <div
          style={{
            width: 1280,
            height: 640,
            display: "flex",
            borderRadius: 40,
            overflow: "hidden",
            background: "rgba(255,255,255,0.06)",
            border: "1px solid rgba(255,255,255,0.14)",
            backdropFilter: "blur(30px)",
            boxShadow:
              "0 60px 120px rgba(0,0,0,0.55), inset 0 1px 0 rgba(255,255,255,0.15)",
            opacity: cardIn,
            transform: `translateY(${cardY}px) scale(${cardScale}) rotateX(${cardRotX}deg) rotateY(${idleTilt}deg)`,
          }}
        >
          <ProductVisual enter={productIn} />

          {/* Contenido */}
          <div
            style={{
              flex: 1,
              padding: "70px 80px",
              display: "flex",
              flexDirection: "column",
              justifyContent: "center",
              color: "white",
            }}
          >
            <div
              style={{
                alignSelf: "flex-start",
                padding: "8px 20px",
                borderRadius: 999,
                fontSize: 20,
                fontWeight: 700,
                letterSpacing: 4,
                background: `linear-gradient(90deg, ${ACCENT_A}, ${ACCENT_B})`,
                opacity: fade(20),
                transform: `translateX(${interpolate(fade(20), [0, 1], [-40, 0])}px)`,
              }}
            >
              NUEVO
            </div>

            <WordReveal
              text="Aurora Pro Max"
              start={26}
              style={{
                fontSize: 88,
                fontWeight: 800,
                letterSpacing: -2,
                marginTop: 24,
                lineHeight: 1.05,
              }}
            />

            <div style={{ display: "flex", gap: 6, marginTop: 16 }}>
              {stars.map((i) => {
                const s = spring({ frame: frame - 40 - i * 3, fps, config: { damping: 9 } });
                return (
                  <span
                    key={i}
                    style={{
                      fontSize: 30,
                      color: "#ffd166",
                      transform: `scale(${s})`,
                      display: "inline-block",
                    }}
                  >
                    ★
                  </span>
                );
              })}
              <span style={{ fontSize: 22, opacity: fade(55) * 0.7, marginLeft: 12, alignSelf: "center" }}>
                4.9 · 2.381 reseñas
              </span>
            </div>

            <WordReveal
              text="Sonido espacial inmersivo, cancelación activa de ruido y 40 horas de batería."
              start={44}
              stagger={1.5}
              style={{
                fontSize: 30,
                lineHeight: 1.45,
                color: "rgba(255,255,255,0.72)",
                marginTop: 24,
                maxWidth: 600,
              }}
            />

            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginTop: 44,
              }}
            >
              <div style={{ opacity: fade(55) }}>
                <div style={{ fontSize: 20, color: "rgba(255,255,255,0.5)", textDecoration: "line-through" }}>
                  249 €
                </div>
                <div
                  style={{
                    fontSize: 72,
                    fontWeight: 800,
                    background: `linear-gradient(90deg, #ffffff, ${ACCENT_B})`,
                    WebkitBackgroundClip: "text",
                    color: "transparent",
                    fontVariantNumeric: "tabular-nums",
                  }}
                >
                  {price} €
                </div>
              </div>

              <div
                style={{
                  position: "relative",
                  overflow: "hidden",
                  padding: "26px 52px",
                  borderRadius: 999,
                  fontSize: 28,
                  fontWeight: 700,
                  background: `linear-gradient(90deg, ${ACCENT_A}, ${ACCENT_B})`,
                  boxShadow: `0 20px 50px rgba(124,92,255,${0.5 * btnIn})`,
                  transform: `scale(${btnIn * pulse})`,
                  opacity: Math.min(1, btnIn),
                }}
              >
                Comprar ahora →
                <div
                  style={{
                    position: "absolute",
                    top: 0,
                    left: shimmerX,
                    width: 80,
                    height: "100%",
                    background:
                      "linear-gradient(90deg, transparent, rgba(255,255,255,0.6), transparent)",
                    transform: "skewX(-20deg)",
                  }}
                />
              </div>
            </div>
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
