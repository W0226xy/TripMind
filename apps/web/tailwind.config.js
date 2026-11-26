/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#1f2926',
        pine: { 50: '#effaf5', 100: '#d9f2e7', 500: '#26946f', 600: '#17795a', 700: '#126047' },
      },
    },
  },
  plugins: [],
}
