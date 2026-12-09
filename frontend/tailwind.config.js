/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', "system-ui", "-apple-system", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "monospace"],
      },
      colors: {
        care: {
          navy: "#0B2239",
          ink: "#102A43",
          teal: "#0B6E6E",
          tealDark: "#074F4F",
          mint: "#D9F2EC",
          sky: "#E6F4F1",
          canvas: "#FAF8F4",
          sand: "#F2EDE4",
          amber: "#D97706",
          coral: "#BE123C",
        },
      },
      boxShadow: {
        card: "0 4px 0 0 rgba(11, 34, 57, 0.07)",
        tactile: "0 3px 0 0 rgba(11, 34, 57, 0.18)",
      },
    },
  },
  plugins: [],
};
