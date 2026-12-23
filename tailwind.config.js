/** @type {import('tailwindcss').Config} */
// Brown and tan, with sharp corners. The templates use Tailwind's stock names (white, black,
// neutral, emerald, red); they're remapped here, so the whole palette lives in this file:
// white = tan paper, black = dark brown, neutral = warm browns, emerald/red = faded green/red.
module.exports = {
  content: ["./templates/**/*.html", "./rooms/**/*.py"],
  theme: {
    extend: {
      colors: {
        white: "#f2e5c6",
        black: "#2b1a10",
        neutral: {
          100: "#f7eedb", 200: "#e3d4b4", 300: "#cdbb9e", 400: "#ac9a83", 500: "#8a7663",
          600: "#6b5747", 700: "#4a3324", 800: "#2f2019", 900: "#1f1512",
        },
        emerald: { 300: "#a6bd9d", 400: "#8fa886" },
        red: { 200: "#e4b8b0", 300: "#d3958c", 400: "#c27d74", 500: "#b06a61" },
        ink: "#160e0b", // page background
        reel: "#0f0907", // film strip body
        frame: "#4a3324", // film strip frames
      },
      fontFamily: {
        // Stand-in for Adobe Arabic; swap the font behind --font-button later.
        button: ["var(--font-button)", "Georgia", "serif"],
      },
    },
    // Sharp corners everywhere.
    borderRadius: { none: "0", sm: "0", DEFAULT: "0", md: "0", lg: "0", xl: "0", "2xl": "0", "3xl": "0", full: "0" },
  },
  plugins: [],
};
