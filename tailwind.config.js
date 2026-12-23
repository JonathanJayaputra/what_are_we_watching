/** @type {import('tailwindcss').Config} */
// Old cinema: warm browns, tan ticket paper, a little marquee gold.
module.exports = {
  content: ["./templates/**/*.html", "./rooms/**/*.py"],
  theme: {
    extend: {
      colors: {
        house: "#120b09", // the dark theatre (page background)
        board: "#1f1512", // buttons and chips on panels
        panel: "#33251c", // panels: warm brown, softer against the page than black
        edge: "#4a3324", // panel borders
        ink: "#1d1311", // text on paper
        paper: "#f2e5c6", // tickets, letterboard, text on dark
        smoke: "#a8968a", // quiet text on dark
        gold: { DEFAULT: "#e2b04a", light: "#f6d77f", dark: "#b07a2a" },
        cocoa: "#4a2e1c", // brown text on tan buttons
        tan: { DEFAULT: "#f2e5c6", dark: "#e3cfa2" }, // button faces
        sage: { DEFAULT: "#8fa886", light: "#a6bd9d" }, // yes (faded green)
        rose: { DEFAULT: "#c27d74", light: "#d3958c" }, // no (faded red)
      },
      fontFamily: {
        // --font-ui (Josefin Sans) for all text, --font-title (Federo) for movie titles. Both are set in input.css.
        ui: ["var(--font-ui)", "ui-sans-serif", "system-ui", "sans-serif"],
        title: ["var(--font-title)", "sans-serif"],
      },
      boxShadow: {
        px: "4px 4px 0 0 #000", // hard pixel shadow
        "px-sm": "2px 2px 0 0 #000",
      },
    },
  },
  plugins: [],
};
