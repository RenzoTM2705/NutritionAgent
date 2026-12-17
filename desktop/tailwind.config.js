/** @type {import('tailwindcss').Config} */

// Identidad de NutritionAgent (ver DESIGN.md en la raíz del proyecto).
// - slate: neutros con un leve tinte verde, del negro del banner al papel.
// - brand: el verde neón del icono (#6FF29A = brand-300) y sus tonos.
// - visor: el cian de los ojos del avatar, solo para el estado «investigando».
// Se sobrescribe «slate» en vez de crear otro nombre para que todos los
// componentes compartan la misma escala de neutros.
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter Variable", "Inter", "Segoe UI", "system-ui", "sans-serif"],
        display: ["Nunito Variable", "Nunito", "Segoe UI", "system-ui", "sans-serif"],
      },
      colors: {
        slate: {
          50: "#F3F6F4",
          100: "#E8EEEA",
          200: "#D4DDD7",
          300: "#B4C1B9",
          400: "#8C9C93",
          500: "#69786F",
          600: "#4C5953",
          700: "#323D38",
          800: "#1D2622",
          900: "#111815",
          950: "#070A09",
        },
        brand: {
          50: "#EDFDF2",
          100: "#D4FBE1",
          200: "#A6F7C2",
          300: "#6FF29A",
          400: "#3FDD78",
          500: "#1FC15D",
          600: "#139B49",
          700: "#117A3C",
          800: "#115F32",
          900: "#0E4D2A",
          950: "#04291A",
        },
        visor: {
          300: "#7DEBF2",
          400: "#4FD8E3",
          500: "#21B9C7",
          700: "#14707A",
        },
      },
      boxShadow: {
        card: "0 1px 2px rgba(7, 10, 9, 0.06), 0 10px 28px -14px rgba(7, 10, 9, 0.22)",
        pop: "0 2px 6px rgba(7, 10, 9, 0.12), 0 24px 48px -20px rgba(7, 10, 9, 0.45)",
        // Brillo del visor: solo en el compositor del chat y el avatar.
        visor: "0 0 0 1px rgba(111, 242, 154, 0.45), 0 6px 28px -6px rgba(111, 242, 154, 0.35)",
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: 0, transform: "translateY(6px)" },
          "100%": { opacity: 1, transform: "translateY(0)" },
        },
        "slide-in": {
          "0%": { opacity: 0, transform: "translateX(16px)" },
          "100%": { opacity: 1, transform: "translateX(0)" },
        },
        "visor-scan": {
          "0%": { backgroundPosition: "-40% 0" },
          "100%": { backgroundPosition: "140% 0" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.22s cubic-bezier(0.16, 1, 0.3, 1)",
        "slide-in": "slide-in 0.24s cubic-bezier(0.16, 1, 0.3, 1)",
        "visor-scan": "visor-scan 1.6s cubic-bezier(0.45, 0, 0.55, 1) infinite",
      },
    },
  },
  plugins: [],
};
