import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

const proxy = {
  '/api': {
    target: 'http://localhost:8000',
    changeOrigin: true,
    rewrite: (path: string) => path.replace(/^\/api/, ''),
  },
}

export default defineConfig(({ mode }) => {
  // 同时支持在项目根目录 .env、frontend/.env 或进程环境变量中配置 VITE_AMAP_*
  const rootEnv = loadEnv(mode, '..', 'VITE_')
  const localEnv = loadEnv(mode, '.', 'VITE_')
  const amapJsKey = process.env.VITE_AMAP_JS_KEY || localEnv.VITE_AMAP_JS_KEY || rootEnv.VITE_AMAP_JS_KEY || ''
  const amapSecurityCode =
    process.env.VITE_AMAP_SECURITY_CODE ||
    localEnv.VITE_AMAP_SECURITY_CODE ||
    rootEnv.VITE_AMAP_SECURITY_CODE ||
    ''

  return {
    plugins: [vue()],
    define: {
      'import.meta.env.VITE_AMAP_JS_KEY': JSON.stringify(amapJsKey),
      'import.meta.env.VITE_AMAP_SECURITY_CODE': JSON.stringify(amapSecurityCode),
    },
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
  }
})
