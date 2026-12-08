import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5173, strictPort: true,
    fs: { deny: ['.env', '.env.*', '*.{crt,pem}', '**/.git/**', '**/data/banking/**'] },
    proxy: { '/bank-scenarios/': 'http://127.0.0.1:8011', '^/bank-demo/(login|check-reference)$': { target: 'http://127.0.0.1:8011', rewrite: path => path.endsWith('/login') ? '/v1/login' : '/v1/demo/check-reference', headers: { connection: 'close' }, agent: false }, '^/bank-demo/read$': { target: 'http://127.0.0.1:8011', rewrite: () => '/', headers: { connection: 'close' }, agent: false }, '/bank-monitor': { target: 'http://127.0.0.1:8012', ws: true }, '/api': { target: 'http://127.0.0.1:8000', ws: true } } }
})


