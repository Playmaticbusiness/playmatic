import React from "react";

export type LogoVariant = "full" | "icon" | "wordmark";
export type LogoSize = "sm" | "md" | "lg";
export type LogoTheme = "dark" | "light";

export interface LogoProps {
  /**
   * 'full': Isotipo 'P' vectorial + wordmark 'PLAYMATIC' en tipografía Orbitron
   * 'icon': Solo el isotipo 'P' vectorial (para estados colapsados o avatares)
   * 'wordmark': Solo el texto 'PLAYMATIC' en Orbitron
   */
  variant?: LogoVariant;
  size?: LogoSize;
  theme?: LogoTheme;
  badgeText?: string | null;
  useAsset?: boolean;
  className?: string;
}

const SIZE_MAP: Record<
  LogoSize,
  {
    boxClass: string;
    svgClass: string;
    wordmarkClass: string;
    subtextClass: string;
    badgeClass: string;
    gapClass: string;
  }
> = {
  sm: {
    boxClass: "h-8 w-8 rounded-lg",
    svgClass: "h-5 w-5",
    wordmarkClass: "text-sm tracking-[0.22em]",
    subtextClass: "text-[9px] tracking-[0.14em]",
    badgeClass: "px-1.5 py-0.5 text-[9px]",
    gapClass: "gap-2.5",
  },
  md: {
    boxClass: "h-9 w-9 rounded-xl",
    svgClass: "h-5 w-5",
    wordmarkClass: "text-[15px] tracking-[0.24em]",
    subtextClass: "text-[10px] tracking-[0.15em]",
    badgeClass: "px-1.5 py-0.5 text-[9px]",
    gapClass: "gap-3",
  },
  lg: {
    boxClass: "h-13 w-13 rounded-2xl",
    svgClass: "h-8 w-8",
    wordmarkClass: "text-2xl tracking-[0.28em]",
    subtextClass: "text-[11px] tracking-[0.18em]",
    badgeClass: "px-2 py-0.5 text-[10px]",
    gapClass: "gap-3.5",
  },
};

export function Logo({
  variant = "full",
  size = "md",
  badgeText = null,
  className = "",
}: LogoProps) {
  const cfg = SIZE_MAP[size];

  return (
    <div
      className={`inline-flex items-center select-none ${cfg.gapClass} ${className}`}
    >
      {/* Vectorial Orbitron 'P' Isotipo (Playmatic Official Mark) */}
      {variant !== "wordmark" && (
        <div
          className={`relative flex shrink-0 items-center justify-center overflow-hidden border border-white/12 bg-[#16181d] shadow-[0_0_24px_rgba(0,242,254,0.14)] transition-all duration-300 group-hover:border-[#00f2fe]/45 ${cfg.boxClass}`}
        >
          <svg
            viewBox="0 0 100 100"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
            className={cfg.svgClass}
            aria-label="Playmatic Isotipo"
          >
            <defs>
              <linearGradient
                id="playmatic_p_metal"
                x1="15%"
                y1="10%"
                x2="85%"
                y2="90%"
              >
                <stop offset="0%" stopColor="#FFFFFF" />
                <stop offset="52%" stopColor="#D4D4D8" />
                <stop offset="100%" stopColor="#8E8E96" />
              </linearGradient>
            </defs>
            <path
              fillRule="evenodd"
              clipRule="evenodd"
              d="M14 16H64C76.7025 16 85 24.0589 85 36V42C85 53.9411 76.7025 62 64 62H31V84H14V16ZM31 30V48H62C66.4183 48 69 45.5 69 41V37C69 32.5 66.4183 30 62 30H31Z"
              fill="url(#playmatic_p_metal)"
            />
          </svg>
        </div>
      )}

      {/* Official PLAYMATIC Geometric Wordmark (Orbitron) */}
      {variant !== "icon" && (
        <div className="flex flex-col justify-center min-w-0">
          <div className="flex items-center gap-2 truncate">
            <span
              className={`truncate font-display font-extrabold uppercase playmatic-gradient-text ${cfg.wordmarkClass}`}
            >
              PLAYMATIC
            </span>
            {badgeText && (
              <span
                className={`rounded-full border border-[#00f2fe]/30 bg-[#00f2fe]/10 font-sans font-bold uppercase tracking-widest text-[#00f2fe] ${cfg.badgeClass}`}
              >
                {badgeText}
              </span>
            )}
          </div>
          {size === "lg" && (
            <span
              className={`mt-1 truncate font-sans font-medium uppercase text-zinc-400 ${cfg.subtextClass}`}
            >
              Tecnología, dinamismo y resultados
            </span>
          )}
        </div>
      )}
    </div>
  );
}

export default Logo;
