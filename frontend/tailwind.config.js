/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#eef4ff',
          500: '#3b6fd4',
          600: '#2f5bb5',
          700: '#24468c',
        },
      },
    },
  },
  plugins: [],
}
