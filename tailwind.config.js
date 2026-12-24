/** @type {import('tailwindcss').Config} */
// What are we watching: plum, straw and mauve on a tan-to-dusk wash (see the mockups).
module.exports = {
  content: ["./templates/**/*.html", "./rooms/**/*.py"],
  theme: {
    extend: {
      colors: {
        // The look from the waww1/waww2 mockups: dark plum blocks on a tan-to-mauve wash,
        // straw and off-white type, mauve for quiet details. Names kept from the old palette.
        house: "#2a2326", // page background (under the wash)
        board: "#3a3034", // chips and secondary buttons on panels
        panel: "#231d20", // panels: the plum of the lineup sidebar
        edge: "#4a3d42", // dividers
        ink: "#231d20", // text on light
        paper: "#f6f1ea", // text on dark
        smoke: "#b8a5a9", // quiet text on dark
        gold: { DEFAULT: "#d8cfae", light: "#efe8cf", dark: "#b5aa85" }, // straw: labels, highlights
        cocoa: "#231d20", // text on straw buttons
        tan: { DEFAULT: "#d8cfae", dark: "#c8bd96" }, // primary button face
        sage: { DEFAULT: "#8fa886", light: "#a6bd9d" }, // yes (faded green)
        rose: { DEFAULT: "#c27d74", light: "#d3958c" }, // no (faded red)
        // The main screen during the draw (waww1/waww2 mockups)
        tv: {
          side: "#231d20", // lineup sidebar
          straw: "#d8cfae", // sidebar text
          mauve: "#8c6c74", // room code and who's in the room
          dusk: "#2a2326", // right edge of the gradient
          white: "#f6f1ea", // title, blurb, vote clock
        },
      },
      fontFamily: {
        // ui = DM Mono (labels, buttons, most text), title = Instrument Serif (movie titles).
        ui: ['"DM Mono"', "ui-monospace", "monospace"],
        title: ['"Instrument Serif"', "serif"],
        // Main screen: DM Mono for labels, Instrument Serif for titles, Crimson Pro for blurbs.
        mono: ['"DM Mono"', "ui-monospace", "monospace"],
        display: ['"Instrument Serif"', "serif"],
        serif: ['"Crimson Pro"', "Georgia", "serif"],
      },
      boxShadow: {
        px: "0 12px 32px rgb(0 0 0 / 0.35)", // popouts and modals
        "px-sm": "none",
      },
    },
  },
  plugins: [],
};
