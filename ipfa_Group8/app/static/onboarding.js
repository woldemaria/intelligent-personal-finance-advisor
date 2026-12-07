(() => {
  const dialog = document.getElementById('finance-onboarding');
  const form = document.getElementById('onboarding-form');
  const errorBox = document.getElementById('onboarding-error');
  const submit = document.getElementById('onboarding-submit');
  const translations = {
    en: {
      kicker: 'YOUR FINANCE SPACE', title: 'Set up your finance profile',
      description: 'Add your monthly income and preferred settings to unlock your personal finance dashboard. You can update these later.',
      income: 'Monthly income', currency: 'Currency', risk: 'Risk preference',
      save: 'Save and continue', saving: 'Saving…',
      footnote: 'This profile is used for budgeting insights. It does not connect to a bank or initiate payments.',
      genericError: 'Could not save your profile. Please check the values and try again.',
      enConservative: 'Conservative', enModerate: 'Moderate', enGrowth: 'Growth-oriented'
    },
    am: {
      kicker: 'የፋይናንስ ቦታዎ', title: 'የፋይናንስ መገለጫዎን ያዘጋጁ',
      description: 'የወርሃዊ ገቢዎን እና ምርጫዎን ያስገቡ። ይህንን መገለጫ በኋላ ማዘመን ይችላሉ።',
      income: 'ወርሃዊ ገቢ', currency: 'ምንዛሬ', risk: 'የአደጋ ምርጫ',
      save: 'አስቀምጥ እና ቀጥል', saving: 'በማስቀመጥ ላይ…',
      footnote: 'ይህ መገለጫ ለበጀት ግንዛቤ ብቻ ይጠቅማል። ከባንክ ጋር አይገናኝም እና ክፍያ አያስጀምርም።',
      genericError: 'መገለጫውን ማስቀመጥ አልተቻለም። መረጃውን ያረጋግጡና ይሞክሩ።',
      enConservative: 'ጥንቃቄтэй', enModerate: 'መካከለኛ', enGrowth: 'ወደ እድገት ያዘነበለ'
    }
  };
  let checking = false;

  function getLanguage() {
    return localStorage.getItem('ipfa_language') === 'am' ? 'am' : 'en';
  }

  function applyLanguage() {
    const lang = translations[getLanguage()];
    document.documentElement.lang = getLanguage();
    document.getElementById('onboarding-kicker').textContent = lang.kicker;
    document.getElementById('onboarding-title').textContent = lang.title;
    document.getElementById('onboarding-description').textContent = lang.description;
    document.getElementById('onboarding-income-label').textContent = lang.income;
    document.getElementById('onboarding-currency-label').textContent = lang.currency;
    document.getElementById('onboarding-risk-label').textContent = lang.risk;
    document.getElementById('onboarding-submit').textContent = lang.save;
    document.querySelector('.onboarding-footnote').textContent = lang.footnote;
    const risk = document.getElementById('onboarding-risk');
    risk.options[0].textContent = lang.enConservative;
    risk.options[1].textContent = lang.enModerate;
    risk.options[2].textContent = lang.enGrowth;
  }

  function api(path, options = {}) {
    const token = localStorage.getItem('ipfa_token');
    const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
    if (token) headers.Authorization = `Bearer ${token}`;
    return fetch(`/api/v1${path}`, { ...options, headers }).then(async response => {
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || translations[getLanguage()].genericError);
      return body;
    });
  }

  async function inspectProfile() {
    if (checking || !localStorage.getItem('ipfa_token')) return;
    checking = true;
    applyLanguage();
    try {
      const state = await api('/finance/profile');
      if (!state.finance_enabled || !state.profile_configured) {
        if (!dialog.open) dialog.showModal();
      } else if (dialog.open) {
        dialog.close();
      }
    } catch (error) {
      if (error.message.includes('Invalid') || error.message.includes('expired') || error.message.includes('Authentication')) {
        document.getElementById('logout')?.click();
      }
    } finally {
      checking = false;
    }
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    errorBox.hidden = true;
    submit.disabled = true;
    submit.textContent = translations[getLanguage()].saving;
    const values = new FormData(form);
    try {
      await api('/finance/activate?enabled=true', { method: 'POST' });
      await api('/finance/profile', {
        method: 'PUT',
        body: JSON.stringify({
          monthly_income: String(values.get('monthly_income')),
          currency: String(values.get('currency')),
          risk_tolerance: String(values.get('risk_tolerance'))
        })
      });
      dialog.close();
      document.getElementById('refresh')?.click();
    } catch (error) {
      errorBox.textContent = error.message || translations[getLanguage()].genericError;
      errorBox.hidden = false;
    } finally {
      submit.disabled = false;
      submit.textContent = translations[getLanguage()].save;
    }
  });

  document.addEventListener('change', event => {
    if (event.target?.id === 'ui-language') applyLanguage();
  });

  // Capture the active token before the existing app handler clears local storage.
  document.addEventListener('click', event => {
    if (event.target.closest('#logout')) {
      const token = localStorage.getItem('ipfa_token');
      if (token) {
        fetch('/api/v1/iam/logout', {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}` },
          keepalive: true
        }).catch(() => {});
      }
      if (dialog.open) dialog.close();
    }
  }, true);

  const appView = document.getElementById('app-view');
  new MutationObserver(() => {
    if (!appView.hidden) inspectProfile();
  }).observe(appView, { attributes: true, attributeFilter: ['hidden'] });

  if (!appView.hidden) inspectProfile();
})();
