/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#050816",
          900: "#0b1020",
          800: "#10192c",
          700: "#15233b"
        },
        aurora: {
          500: "#4af2c8",
          400: "#7df5d7"
        },
        ember: {
          500: "#ff9657",
          400: "#ffb07e"
        },
        signal: {
          red: "#ff6b82",
          amber: "#ffc14d",
          green: "#3dd598"
        }
      },
      fontFamily: {
        display: ["\"Space Grotesk\"", "sans-serif"],
        body: ["\"IBM Plex Sans\"", "sans-serif"]
      },
      boxShadow: {
        glow: "0 24px 80px rgba(4, 12, 24, 0.45)"
      }
    }
  },
  plugins: []
};
