import { defineConfig } from 'vite';
import path from 'path';
import { htmlIncludesPlugin } from './htmlIncludesPlugin.js';

const buildTag = process.env.VITE_BUILD_TAG ? `-${process.env.VITE_BUILD_TAG}` : '';

export default defineConfig({
  root: '.',
  base: '/',
  publicDir: 'public',
  plugins: [htmlIncludesPlugin({ root: path.resolve(__dirname) })],
  build: {
    outDir: '../wyniki/static',
    emptyOutDir: true,
    assetsDir: 'assets',
    rollupOptions: {
      output: {
        entryFileNames: `assets/[name]-[hash]${buildTag}.js`,
        chunkFileNames: `assets/[name]-[hash]${buildTag}.js`,
        assetFileNames: ({ name }) => {
          const ext = path.extname(name || '');
          const baseName = path.basename(name || 'asset', ext);
          return `assets/${baseName}-[hash]${buildTag}${ext}`;
        }
      },
      input: {
        main: path.resolve(__dirname, 'index.html'),
        admin: path.resolve(__dirname, 'admin.html'),
        adminLogin: path.resolve(__dirname, 'admin-login.html'),
        organizer: path.resolve(__dirname, 'organizer.html'),
        organizerLogin: path.resolve(__dirname, 'organizer-login.html'),
        panel: path.resolve(__dirname, 'panel.html'),
        embed: path.resolve(__dirname, 'embed.html'),
        office: path.resolve(__dirname, 'office.html'),
        umpire: path.resolve(__dirname, 'umpire.html'),
        privacy: path.resolve(__dirname, 'privacy.html'),
        overlay: path.resolve(__dirname, 'overlay.html')
      }
    }
  },
  server: {
    port: 5173,
    strictPort: false,
    host: true,
    proxy: {
      '/api': {
        // This machine's backend (compose publishes 8087). Set VITE_API_PROXY to use another.
        target: process.env.VITE_API_PROXY || 'http://127.0.0.1:8087',
        changeOrigin: true,
      },
    },
  }
});
