// Açık/koyu tema yönetimi (localStorage + sistem tercihi + Bootstrap data-bs-theme)

const STORAGE_KEY = 'theme';

function getInitialTheme() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    // localStorage erişilemiyorsa sistem tercihine düş
  }
  if (window.matchMedia) {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  return 'light';
}

function applyTheme(theme, els) {
  const isDark = theme === 'dark';
  document.documentElement.classList.toggle('dark', isDark);
  document.documentElement.setAttribute('data-bs-theme', isDark ? 'dark' : 'light');

  if (els.button) {
    const labelText = isDark ? 'Aydınlık moda geç' : 'Karanlık moda geç';
    els.button.setAttribute('aria-label', labelText);
    els.button.setAttribute('aria-pressed', String(isDark));
    els.button.setAttribute('title', labelText);
  }
  if (els.icon) {
    els.icon.className = isDark ? 'bi bi-sun' : 'bi bi-moon';
  }
  if (els.label) {
    els.label.textContent = isDark ? 'Aydınlık Mod' : 'Karanlık Mod';
  }
}

export function initTheme({ button, icon, label }) {
  const els = { button, icon, label };
  let current = getInitialTheme();
  applyTheme(current, els);

  if (button) {
    button.addEventListener('click', () => {
      current = current === 'dark' ? 'light' : 'dark';
      try {
        localStorage.setItem(STORAGE_KEY, current);
      } catch {
        // ignore
      }
      applyTheme(current, els);
    });
  }

  if (window.matchMedia) {
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    media.addEventListener('change', (event) => {
      try {
        if (localStorage.getItem(STORAGE_KEY)) return;
      } catch {
        // ignore
      }
      current = event.matches ? 'dark' : 'light';
      applyTheme(current, els);
    });
  }
}
