export default {
  plugins: {
    '@tailwindcss/postcss': {},
    // Tailwind v4 prefixes its own output; the other stylesheets still need this.
    autoprefixer: {},
  },
};
