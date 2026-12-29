/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#142321',
        canvas: '#f4f7f6',
        brand: {
          50: '#ecfdf9',
          100: '#d1faef',
          500: '#159b87',
          600: '#0f7e70',
          700: '#10655b',
          900: '#123f3a'
        }
      },
      boxShadow: {
        card: '0 12px 32px rgba(17, 56, 50, 0.07)'
      }
    },
  },
  plugins: [],
}
