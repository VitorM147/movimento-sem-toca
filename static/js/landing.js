/* landing.js — carrossel, plano personalizado, mapa e verificador de CEP */
(() => {
  const WA = document.body.dataset.wa;
  const $ = (id) => document.getElementById(id);

  /* ---------- Carrossel (os textos já vêm renderizados pelo servidor) ---------- */
  const slides = [...document.querySelectorAll('.hero-slide')];
  const dotsWrap = $('heroDots');
  let atual = 0, timer = null;
  const reduz = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const dots = slides.map((_, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('role', 'tab');
    b.setAttribute('aria-label', `Slide ${i + 1} de ${slides.length}`);
    b.addEventListener('click', () => ir(i));
    dotsWrap.appendChild(b);
    return b;
  });

  function ir(i) {
    slides[atual].classList.remove('active'); slides[atual].setAttribute('aria-hidden', 'true');
    dots[atual].classList.remove('active'); dots[atual].setAttribute('aria-selected', 'false');
    atual = (i + slides.length) % slides.length;
    slides[atual].classList.add('active'); slides[atual].removeAttribute('aria-hidden');
    dots[atual].classList.add('active'); dots[atual].setAttribute('aria-selected', 'true');
    reiniciar();
  }
  function reiniciar() {
    clearInterval(timer);
    if (!reduz) timer = setInterval(() => ir(atual + 1), 6500);
  }
  document.querySelector('.hero-arrow.prev').addEventListener('click', () => ir(atual - 1));
  document.querySelector('.hero-arrow.next').addEventListener('click', () => ir(atual + 1));
  const hero = $('hero');
  hero.addEventListener('mouseenter', () => clearInterval(timer));
  hero.addEventListener('mouseleave', reiniciar);
  ir(0);

  /* ---------- Adicionar ao carrinho sem recarregar a página ---------- */
  document.querySelectorAll('form[data-add]').forEach((form) => {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = form.querySelector('button');
      btn.disabled = true;
      try {
        const r = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { 'X-Requested-With': 'fetch' } });
        const d = await r.json();
        if (!r.ok || !d.ok) throw new Error(d.mensagem || 'erro');
        window.atualizarCarrinho(d.qtd);
        window.mostrarAviso(d.mensagem, 'cart', { href: form.dataset.cart, texto: 'Ver carrinho' });
        btn.disabled = false;
      } catch (err) {
        form.submit();            // sem rede/sessão válida: segue o fluxo normal (POST + redirect)
      }
    });
  });

  /* ---------- Modal do plano personalizado (continua via WhatsApp) ---------- */
  window.openModal = (id) => $(id).classList.add('open');
  window.closeModal = (id) => $(id).classList.remove('open');
  document.querySelectorAll('.modal-overlay').forEach((m) =>
    m.addEventListener('click', (e) => { if (e.target === m) m.classList.remove('open'); }));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') document.querySelectorAll('.modal-overlay.open').forEach((m) => m.classList.remove('open'));
  });
  window.sendCustomPlan = () => {
    const v = (id) => $(id).value;
    const msg = `Olá, quero montar um plano personalizado. Imóvel: ${v('custType')}, aproximadamente ${v('custSize') || 'não informado'} m². ` +
                `Praga identificada: ${v('custPest')}. Frequência desejada: ${v('custFreq')}.`;
    window.open(`https://wa.me/${WA}?text=${encodeURIComponent(msg)}`, '_blank', 'noopener');
    window.closeModal('customModal');
  };

  /* ---------- Mapa (Leaflet) ---------- */
  if (window.L && $('realMap')) {
    const map = L.map('realMap', { scrollWheelZoom: false }).setView([-23.58, -46.62], 9.5);
    L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png',
      { attribution: '&copy; OpenStreetMap &copy; CARTO', maxZoom: 18 }).addTo(map);
    L.circle([-23.58, -46.62], { radius: 42000, color: '#0F9D58', weight: 2, fillColor: '#0F9D58', fillOpacity: 0.08 }).addTo(map);
    const icone = L.divIcon({
      className: '', iconSize: [14, 14], iconAnchor: [7, 7],
      html: '<div style="width:14px;height:14px;background:#0F9D58;border:2px solid #fff;border-radius:50%;box-shadow:0 2px 6px rgba(0,0,0,.3);"></div>',
    });
    [["São Paulo (Capital)", -23.5505, -46.6333], ["Guarulhos", -23.4628, -46.5333], ["Osasco", -23.5325, -46.7917],
     ["Barueri", -23.5106, -46.8761], ["Santo André", -23.6639, -46.5383], ["São Bernardo do Campo", -23.6939, -46.5650],
     ["São Caetano do Sul", -23.6229, -46.5546], ["Diadema", -23.6858, -46.6203], ["Taboão da Serra", -23.6089, -46.7572],
     ["Carapicuíba", -23.5225, -46.8356]].forEach(([nome, lat, lng]) =>
      L.marker([lat, lng], { icon: icone, title: nome }).addTo(map).bindPopup(nome));
  }

  /* ---------- Verificador de CEP (ViaCEP) ---------- */
  const norm = (s) => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/-/g, ' ').replace(/\s+/g, ' ').trim();
  const rmsp = new Set(JSON.parse($('rmsp-data').textContent).map(norm));
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const input = $('cepInput'), box = $('cepResult');
  input.addEventListener('input', () => {
    const d = input.value.replace(/\D/g, '').slice(0, 8);
    input.value = d.length > 5 ? d.slice(0, 5) + '-' + d.slice(5) : d;
  });
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') window.checkCep(); });

  window.checkCep = async () => {
    const raw = input.value.replace(/\D/g, '');
    const mostrar = (cls, html) => { box.className = 'cep-result show ' + cls; box.innerHTML = html; };
    if (raw.length !== 8) return mostrar('err', '⚠️ Digite um CEP válido com 8 dígitos.');
    mostrar('err', 'Verificando...');
    try {
      const data = await (await fetch(`https://viacep.com.br/ws/${raw}/json/`)).json();
      if (data.erro) return mostrar('err', '❌ CEP não encontrado. Confira os números digitados.');
      const cidade = data.localidade || '';
      if (data.uf === 'SP' && rmsp.has(norm(cidade)))
        mostrar('ok', `✅ Boa notícia! Atendemos <b>${esc(cidade)} - ${esc(data.uf)}</b>. Adicione um plano ao carrinho para agendar sua visita.`);
      else
        mostrar('no', `😕 Ainda não confirmamos cobertura em <b>${esc(cidade || 'sua região')} - ${esc(data.uf || '')}</b>. Fale com a gente — avaliamos exceções fora da área padrão.`);
    } catch (e) {
      mostrar('err', '⚠️ Não foi possível verificar agora. Tente novamente em instantes.');
    }
  };
})();
