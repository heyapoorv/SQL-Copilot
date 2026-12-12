/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        background: "#080B12",
        surface: "#111827",
        "surface-high": "#1E263A",
        card: "#151B2B",
        outline: "#293040",
        primary: "#3B82F6", // Electric Blue
        "primary-hover": "#2563EB",
        accent: "#8B5CF6", // Violet gradient
        success: "#10B981", // Emerald green
        warning: "#F59E0B", // Amber
        error: "#EF4444", // Red
        "on-background": "#F3F4F6",
        "on-surface": "#D1D5DB",
        "on-card": "#9CA3AF"
      },
      fontFamily: {
        sans: ["Inter", "sans-serif"],
        mono: ['"JetBrains Mono"', "monospace"],
      },
      spacing: {
        '2': '8px',
      }
    },
  },
  plugins: [],
}
