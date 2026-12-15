import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Varsayılan "localhost" macOS'ta yalnızca IPv6 (::1) dinler; o zaman http://127.0.0.1:5173 açılmaz.
  // IPv4 adresinde dinlenir: localhost da tarayıcıda 127.0.0.1'e düşerek açılır. API CORS ayarı iki adrese de izin verir.
  server: { host: '127.0.0.1', port: 5173, strictPort: true },
})
