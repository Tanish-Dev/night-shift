import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        base: "#f5f6f8",
        surface: "#ffffff",
        raised: "#f0f1f5",
        line: "#e2e4ea",
        muted: "#667085",
        accent: "#2563eb",
        ok: "#059669",
        warn: "#b45309",
        crit: "#dc2626",
        ink: "#0d0f12",
        brand: "#3fe36b",
        "brand-deep": "#17c454",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      keyframes: {
        "fade-up": { from: { opacity: "0", transform: "translateY(6px)" }, to: { opacity: "1", transform: "none" } },
        pulse2: { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.35" } },
      },
      animation: {
        "fade-up": "fade-up .28s ease-out both",
        pulse2: "pulse2 1.8s ease-in-out infinite",
      },
    },
  },
  plugins: [],
} satisfies Config;
