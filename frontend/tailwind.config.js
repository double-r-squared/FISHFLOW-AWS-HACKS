/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Cool slate + deep water-blue palette. No cream, no terracotta,
        // no pure white. WCAG AA verified for ink-on-paper and ink-on-card.
        paper: '#E2E8F0',       // slate-200, page background
        card: '#F8FAFC',        // slate-50, elevated form/card surface
        ink: '#0F172A',         // slate-900, primary text
        accent: '#0369A1',      // sky-700, brand / primary action
        'accent-dark': '#075985', // sky-800, hover
        quiet: '#64748B',       // slate-500, secondary text
        verdict: {
          green: '#15803d',
          amber: '#b45309',
          red: '#b91c1c',
        },
      },
    },
  },
  plugins: [],
}
