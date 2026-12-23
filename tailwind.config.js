/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./templates/**/*.html", "./rooms/**/*.py"],
  theme: {
    extend: {
      colors: {
        ink: "#231f20", // page background from the mockup
        reel: "#141213", // film strip body
        frame: "#6c6a6b", // film strip frames
      },
      fontFamily: {
        // Stand-in for Adobe Arabic; swap the font behind --font-button later.
        button: ["var(--font-button)", "Georgia", "serif"],
      },
    },
  },
  plugins: [],
};
