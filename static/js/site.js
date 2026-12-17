/* site.js — comportamentos comuns a todas as páginas */
(() => {
  const header = document.getElementById('siteHeader');
  if (header) {
    const onScroll = () => header.classList.toggle('scrolled', window.scrollY > 10);
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }

  // Menu mobile
  const nav = document.getElementById('mainNav');
  const toggle = document.getElementById('menuToggle');
  if (nav && toggle) {
    const set = (open) => { nav.classList.toggle('open', open); toggle.setAttribute('aria-expanded', String(open)); };
    toggle.addEventListener('click', () => set(!nav.classList.contains('open')));
    nav.addEventListener('click', (e) => { if (e.target.closest('a')) set(false); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') set(false); });
  }

  // Avisos (flash): somem sozinhos; erros ficam mais tempo
  const agendar = (el) => {
    const fechar = () => { el.classList.add('gone'); setTimeout(() => el.remove(), 300); };
    el.addEventListener('click', (e) => { if (!e.target.closest('a')) fechar(); });
    setTimeout(fechar, el.classList.contains('erro') ? 9000 : 5000);
  };
  document.querySelectorAll('.flash').forEach(agendar);

  // Aviso criado pelo JavaScript (ex.: "adicionado ao carrinho" sem recarregar a página)
  window.mostrarAviso = (texto, cat = 'ok', link = null) => {
    let wrap = document.querySelector('.flash-wrap');
    if (!wrap) {
      wrap = document.createElement('div');
      wrap.className = 'flash-wrap';
      wrap.setAttribute('role', 'status');
      wrap.setAttribute('aria-live', 'polite');
      document.body.appendChild(wrap);
    }
    const el = document.createElement('div');
    el.className = 'flash ' + cat;
    const span = document.createElement('span');
    span.textContent = texto;
    el.appendChild(span);
    if (link) { const a = document.createElement('a'); a.href = link.href; a.textContent = link.texto; el.appendChild(a); }
    wrap.appendChild(el);
    agendar(el);
  };

  // Atualiza o número no ícone do carrinho
  window.atualizarCarrinho = (n) => {
    const btn = document.querySelector('.cart-btn');
    if (!btn) return;
    let badge = btn.querySelector('.cart-badge');
    if (n > 0) {
      if (!badge) { badge = document.createElement('span'); badge.className = 'cart-badge'; btn.appendChild(badge); }
      badge.textContent = n;
    } else if (badge) {
      badge.remove();
    }
    btn.setAttribute('aria-label', `Carrinho, ${n} ${n === 1 ? 'item' : 'itens'}`);
  };
})();
