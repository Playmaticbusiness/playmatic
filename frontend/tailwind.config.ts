import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        playmatic: {
          bg: "#121316",
          surface: "#16181d",
          elevated: "#1c1f26",
          cyan: "#00f2fe",
          sky: "#38bdf8",
          indigo: "#6366f1",
          violet: "#8b5cf6",
          purple: "#7b2cbf",
        },
        primary: {
          DEFAULT: "#00f2fe",
          50: "#ecfeff",
          100: "#cffafe",
          200: "#a5f3fc",
          300: "#67e8f9",
          400: "#22d3ee",
          500: "#00f2fe",
          600: "#0891b2",
          700: "#0e7490",
          800: "#155e75",
          900: "#164e63",
        },
        brand: {
          50: "#ecfeff",
          100: "#cffafe",
          500: "#00f2fe",
          600: "#38bdf8",
          700: "#6366f1",
          900: "#8b5cf6",
        },
      },
      fontFamily: {
        sans: [
          "var(--font-inter)",
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        display: [
          "var(--font-orbitron)",
          "Orbitron",
          "Inter",
          "sans-serif",
        ],
      },
      backgroundImage: {
        "playmatic-gradient":
          "linear-gradient(135deg, #00f2fe 0%, #38bdf8 38%, #6366f1 70%, #8b5cf6 100%)",
        "playmatic-subtle":
          "linear-gradient(135deg, rgba(0, 242, 254, 0.14) 0%, rgba(139, 92, 246, 0.14) 100%)",
      },
    },
  },
  plugins: [],
};

export default config;
