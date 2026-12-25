export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          DEFAULT: "#00896b",
          hover: "#00735a",
          soft: "#e6f7f2",
          border: "#c2ebe0",
        },
        surface: {
          bg: "#f4f7f7",
          card: "#ffffff",
          border: "#e2e8e8",
        },
        ink: {
          primary: "#12232e",
          secondary: "#5b6d75",
          muted: "#7c8d95",
        },
      },
      fontFamily: {
        sans: ['"Inter"', '"Segoe UI"', "system-ui", "-apple-system", "sans-serif"],
      },
    },
  },
  plugins: [],
};
