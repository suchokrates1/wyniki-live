/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./*.html",
    "./src/**/*.{js,ts,jsx,tsx}",
    // The parts index.html was split into. Older partials stay unscanned: adding
    // them brings in rules the public page does not have today.
    "./src/pages/public/header.html",
    "./src/pages/public/liveCourts.html",
    "./src/pages/public/liveBracket.html",
    "./src/pages/public/liveSchedule.html",
    "./src/pages/public/liveScheduleDays.html",
    "./src/pages/public/liveSchedulePast.html",
    "./src/pages/public/liveHistory.html",
    "./src/pages/public/tournamentHistory.html",
    "./src/pages/public/tournamentBracket.html",
    "./src/pages/public/tournamentSchedule.html",
    "./src/pages/public/tournamentMatches.html",
    "./src/pages/public/players.html",
    "./src/pages/public/footer.html"
  ],
  theme: {
    extend: {
      colors: {
        'tennis-green': {
          50: '#f0fdf4',
          100: '#dcfce7',
          200: '#bbf7d0',
          300: '#86efac',
          400: '#4ade80',
          500: '#22c55e',
          600: '#16a34a',
          700: '#15803d',
          800: '#166534',
          900: '#14532d',
        },
      },
      fontFamily: {
        sans: ['"Atkinson Hyperlegible Next Variable"', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"Atkinson Hyperlegible Mono Variable"', 'ui-monospace', 'monospace'],
      },
      animation: {
        'pulse-slow': 'pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'bounce-slow': 'bounce 2s infinite',
      }
    },
  },
  plugins: [
    require('daisyui'),
    require('@tailwindcss/forms'),
    require('@tailwindcss/typography')
  ],
  daisyui: {
    themes: [
      {
        light: {
          ...require("daisyui/src/theming/themes")["light"],
          primary: "#22c55e",
          secondary: "#1b8941",
          accent: "#0b6d34",
          neutral: "#f9f9f7",
          "base-100": "#ffffff",
          info: "#3b82f6",
          success: "#22c55e",
          warning: "#f59e0b",
          error: "#ef4444"
        },
        dark: {
          ...require("daisyui/src/theming/themes")["dark"],
          primary: "#22c55e",
          secondary: "#1b8941",
          accent: "#0b6d34",
          neutral: "#371541",
          "base-100": "#0f172a",
          info: "#3b82f6",
          success: "#22c55e",
          warning: "#f59e0b",
          error: "#ef4444"
        }
      }
    ],
    darkTheme: "dark",
    base: true,
    styled: true,
    utils: true,
    logs: false
  },
};
