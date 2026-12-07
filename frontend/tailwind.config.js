/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      // Deloitte theme: black + Deloitte green. Token names kept so every page follows the theme.
      colors: { navy: "#000000", charcoal: "#262626", mist: "#F2F2F2", gold: "#86BC25", deepgreen: "#26890D", coolgrey: "#53565A" },
      fontFamily: { sans: ["Inter", "system-ui", "sans-serif"] },
    },
  },
  plugins: [],
};
