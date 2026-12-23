/** @type {import('tailwindcss').Config} */
// Old cinema: velvet curtains, marquee gold, ticket paper, a warm near-black house.
module.exports = {
  content: ["./templates/**/*.html", "./rooms/**/*.py"],
  theme: {
    extend: {
      colors: {
        house: "#120b09", // the dark theatre (page background)
        board: "#1f1512", // panels
        edge: "#4a3324", // panel borders
        ink: "#1d1311", // text on paper
        paper: "#f2e5c6", // tickets, letterboard, text on dark
        smoke: "#a8968a", // quiet text on dark
        gold: { DEFAULT: "#e2b04a", light: "#f6d77f", dark: "#b07a2a" },
        velvet: { DEFAULT: "#8e1b22", light: "#b3343c", dark: "#4f0d12" },
      },
      fontFamily: {
        // Silkscreen (8-bit) for all text; EB Garamond only for movie titles.
        button: ["var(--font-serif)", "Georgia", "serif"],
        serif: ["var(--font-serif)", "Georgia", "serif"],
        pixel: ["Silkscreen", "ui-monospace", "monospace"],
      },
      boxShadow: {
        px: "4px 4px 0 0 #000", // hard pixel shadow
        "px-sm": "2px 2px 0 0 #000",
      },
    },
  },
  plugins: [],
};
