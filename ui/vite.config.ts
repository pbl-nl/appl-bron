import { defineConfig } from 'vite'
import path from 'path'
import { webuiPrefix } from './src/lib/constants'
import react from '@vitejs/plugin-react-swc'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    {
      name: 'scp-dutch-toast-label',
      // Sonner 1.7 exposes the container label but not its close-button label.
      // Localize the bundled copy without editing the shared dependency.
      transform(code, id) {
        if (/[/\\]sonner[/\\]dist[/\\]/.test(id)) {
          return { code: code.replace(/Close toast/g, 'Melding sluiten'), map: null }
        }
      }
    }
  ],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src')
    }
  },
  // base: import.meta.env.VITE_BASE_URL || '/webui/',
  base: webuiPrefix,
  build: {
    outDir: path.resolve(__dirname, '../webui'),
    emptyOutDir: true,
    chunkSizeWarningLimit: 3800,
    rollupOptions: {
      // Let Vite handle chunking automatically to avoid circular dependency issues
      output: {
        // Ensure consistent chunk naming format
        chunkFileNames: 'assets/[name]-[hash].js',
        // Entry file naming format
        entryFileNames: 'assets/[name]-[hash].js',
        // Asset file naming format
        assetFileNames: 'assets/[name]-[hash].[ext]'
      }
    }
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: Object.fromEntries(
      ['/health', '/auth-status', '/login', '/query', '/pilot', '/documents', '/graphs',
        '/graph', '/bibliotheek', '/publicaties', '/api', '/docs', '/openapi.json']
        .map(endpoint => [endpoint, { target: 'http://127.0.0.1:9635', changeOrigin: true }])
    )
  }
})
