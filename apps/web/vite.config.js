import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react-swc';
import path from 'node:path';
export default defineConfig({
    plugins: [react()],
    resolve: {
        alias: {
            '@': path.resolve(__dirname, './src'),
        },
    },
    server: {
        port: 15173,
        host: true,
        proxy: {
            '/api': {
                target: 'http://localhost:18000',
                changeOrigin: true,
            },
            '/ws': {
                target: 'http://localhost:18000',
                changeOrigin: true,
                ws: true,
            },
        },
    },
});
