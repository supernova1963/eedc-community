/** @type {import('tailwindcss').Config} */
export default {
  // Die neue Oberfläche (src/dz/, eigener Build ohne Tailwind) wird nicht durchsucht: ihre Wörter dürfen das CSS der
  // alten Oberfläche nicht verändern («Community-Site: Neu», Schritt A2b).
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}', '!./src/dz/**'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        solar: {
          50: '#fffbeb',
          100: '#fef3c7',
          200: '#fde68a',
          300: '#fcd34d',
          400: '#fbbf24',
          500: '#f59e0b',
          600: '#d97706',
          700: '#b45309',
          800: '#92400e',
          900: '#78350f',
        },
      },
    },
  },
  plugins: [],
}
