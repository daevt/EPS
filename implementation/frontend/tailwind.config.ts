import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./simulator.html", "./src/**/*.{ts,tsx}"],
  theme: { extend: {} },
  plugins: [],
} satisfies Config;
