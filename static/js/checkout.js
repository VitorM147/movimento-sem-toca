/* checkout.js — conveniências do formulário. O SERVIDOR valida tudo de novo. */
(() => {
  const $ = (id) => document.getElementById(id);
  const digits = (s) => (s || '').replace(/\D/g, '');
  const norm = (s) => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/-/g, ' ').replace(/\s+/g, ' ').trim();
  const rmsp = new Set(JSON.parse($('rmsp-data').textContent).map(norm));

  /* ---------- Máscaras ---------- */
  const maskDoc = (v) => {
    const d = digits(v).slice(0, 14);
    if (d.length <= 11) return d.replace(/(\d{3})(\d)/, '$1.$2').replace(/(\d{3})(\d)/, '$1.$2').replace(/(\d{3})(\d{1,2})$/, '$1-$2');
    return d.replace(/^(\d{2})(\d)/, '$1.$2').replace(/^(\d{2})\.(\d{3})(\d)/, '$1.$2.$3').replace(/\.(\d{3})(\d)/, '.$1/$2').replace(/(\d{4})(\d)/, '$1-$2');
  };
  const maskTel = (v) => {
    const d = digits(v).slice(0, 11);
    if (d.length <= 2) return d;
    if (d.length <= 6) return `(${d.slice(0, 2)}) ${d.slice(2)}`;
    if (d.length <= 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
    return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  };
  const maskCep = (v) => { const d = digits(v).slice(0, 8); return d.length > 5 ? `${d.slice(0, 5)}-${d.slice(5)}` : d; };
  const maskCard = (v) => {
    const d = digits(v).slice(0, 19);
    if (/^3[47]/.test(d)) return [d.slice(0, 4), d.slice(4, 10), d.slice(10, 15)].filter(Boolean).join(' ');
    return d.replace(/(\d{4})(?=\d)/g, '$1 ');
  };
  const maskExp = (v) => { const d = digits(v).slice(0, 4); return d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d; };
  const brand = (n) => {
    if (/^(4011|4312|4389|4514|4576|5041|5066|5067|509|6277|6362|6363|650|6516|6550)/.test(n)) return 'Elo';
    if (/^4/.test(n)) return 'Visa';
    if (/^(5[1-5]|222[1-9]|22[3-9]|2[3-6]|27[01]|2720)/.test(n)) return 'Mastercard';
    if (/^3[47]/.test(n)) return 'American Express';
    return '';
  };

  const ligar = (id, fn) => { const el = $(id); el.addEventListener('input', () => { el.value = fn(el.value); }); el.value = fn(el.value); };
  ligar('documento', maskDoc);
  ligar('telefone', maskTel);
  ligar('cep', maskCep);
  $('cep').addEventListener('input', buscarCep);
  $('uf').addEventListener('input', (e) => { e.target.value = e.target.value.replace(/[^a-zA-Z]/g, '').toUpperCase(); });
  $('cartao_validade').addEventListener('input', (e) => { e.target.value = maskExp(e.target.value); });
  $('cartao_cvv').addEventListener('input', (e) => { e.target.value = digits(e.target.value); });
  $('cartao_numero').addEventListener('input', (e) => {
    e.target.value = maskCard(e.target.value);
    const b = brand(digits(e.target.value));
    $('brandTag').textContent = b;
    $('cartao_cvv').maxLength = b === 'American Express' ? 4 : 3;
  });

  /* ---------- Cartão x Pix ---------- */
  const alternar = () => {
    const pix = document.querySelector('input[name="metodo"]:checked').value === 'pix';
    $('cardFields').hidden = pix;
    $('pixFields').hidden = !pix;
  };
  document.querySelectorAll('input[name="metodo"]').forEach((r) => r.addEventListener('change', alternar));
  alternar();

  /* ---------- CEP: preenche o endereço e avisa se atendemos ---------- */
  let ultimo = '';
  async function buscarCep() {
    const raw = digits($('cep').value), st = $('cepStatus');
    if (raw.length !== 8) { st.className = 'cep-status'; st.textContent = ''; ultimo = ''; return; }
    if (raw === ultimo) return;
    ultimo = raw;
    st.className = 'cep-status'; st.textContent = 'Buscando endereço...';
    try {
      const d = await (await fetch(`https://viacep.com.br/ws/${raw}/json/`)).json();
      if (digits($('cep').value) !== raw) return;
      if (d.erro) { st.className = 'cep-status bad'; st.textContent = 'CEP não encontrado. Preencha o endereço manualmente.'; return; }
      if (d.logradouro) $('rua').value = d.logradouro;
      if (d.bairro) $('bairro').value = d.bairro;
      $('cidade').value = d.localidade || '';
      $('uf').value = d.uf || '';
      if (d.uf === 'SP' && rmsp.has(norm(d.localidade))) {
        st.className = 'cep-status ok'; st.textContent = `✔ Atendemos ${d.localidade}.`;
        $('numero').focus();
      } else {
        st.className = 'cep-status bad';
        st.textContent = `Ainda não atendemos ${d.localidade || 'essa região'} - ${d.uf || ''}. Fale com a gente pelo WhatsApp.`;
      }
    } catch (e) {
      st.className = 'cep-status bad'; st.textContent = 'Não foi possível buscar o CEP agora. Preencha manualmente.';
    }
  }

  /* ---------- Some o erro do campo assim que a pessoa o corrige ---------- */
  $('coForm').addEventListener('input', (e) => {
    const f = e.target.closest('.f');
    if (!f) return;
    f.classList.remove('err');
    const msg = f.querySelector('.err-msg');
    if (msg) msg.remove();
  });

  /* ---------- Evita clique duplo (e cobrança duplicada) ---------- */
  const form = $('coForm'), btn = $('coSubmit'), rotulo = btn.textContent;
  form.addEventListener('submit', () => { btn.disabled = true; btn.textContent = 'Processando...'; });
  window.addEventListener('pageshow', () => { btn.disabled = false; btn.textContent = rotulo; });

  // Se o servidor devolveu erros, leva o foco ao primeiro campo com problema
  const primeiro = document.querySelector('.f.err input, .f.err select');
  if (primeiro) primeiro.focus({ preventScroll: false });
})();
