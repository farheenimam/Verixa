/* The saved theme is applied before the page draws, so it never flashes the wrong one.
   A separate file because the Content-Security-Policy in backend/main.py refuses inline scripts. */
document.documentElement.dataset.theme = 'light';  // light is the default, also when storage is blocked
try { if (localStorage.getItem('verixa-theme') === 'dark') document.documentElement.dataset.theme = 'dark'; } catch (e) {}
