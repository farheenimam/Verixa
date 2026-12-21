import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import { readFileSync } from 'node:fs';

// The FastAPI server. `npm run dev` forwards API calls to it, so the session cookie works on the dev server too.
const BACKEND = 'http://localhost:8000';

// FastAPI serves auth.html at /login and /signup. The dev server does the same.
function loginPages(): Plugin {
  return {
    name: 'verixa-login-pages',
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        const [path, query] = (req.url ?? '').split('?');
        if (['/login', '/signup', '/forgot-password', '/reset-password', '/verify-email'].includes(path)) req.url = '/auth.html' + (query ? '?' + query : '');
        next();
      });
    },
  };
}

// Crawlers that do not run JavaScript, as most AI assistants' do not, read the landing page's questions in its HTML.
// The text has one source, src/landing/faq.json, so it always matches the visible section.
function faqInHtml(): Plugin {
  return {
    name: 'verixa-faq-html',
    transformIndexHtml(html) {
      const faq: { q: string; a: string }[] = JSON.parse(readFileSync(new URL('./src/landing/faq.json', import.meta.url), 'utf-8'));
      const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
      const data = { '@type': 'FAQPage', mainEntity: faq.map(f => (
        { '@type': 'Question', name: f.q, acceptedAnswer: { '@type': 'Answer', text: f.a } })) };
      return html
        .replace('"__FAQ_DATA__"', () => JSON.stringify(data).replace(/</g, '\\u003c'))
        .replace('<!--FAQ-->', () => faq.map(f => `<h2>${esc(f.q)}</h2><p>${esc(f.a)}</p>`).join(''));
    },
  };
}

export default defineConfig({
  plugins: [react(), loginPages(), faqInHtml()],
  build: {
    // Three separate pages, each with its own entry file in src/
    rollupOptions: {
      input: { landing: 'index.html', auth: 'auth.html', dashboard: 'verixa_prototype.html' },
    },
  },
  server: {
    proxy: {
      '/api': { target: BACKEND, ws: true },  // ws: the live status WebSocket at /api/live
      '^/auth/': BACKEND,
      '/webhooks': BACKEND,
    },
  },
});
