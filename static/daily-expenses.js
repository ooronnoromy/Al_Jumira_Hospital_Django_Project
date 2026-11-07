(() => {
  const notice = document.getElementById('categorySuccess');
  let noticeTimer;
  function showSuccess(message) {
    window.clearTimeout(noticeTimer);
    notice.textContent = message;
    notice.hidden = false;
    noticeTimer = window.setTimeout(() => { notice.hidden = true; notice.textContent = ''; }, 5000);
  }
  if (notice && notice.textContent.trim()) {
    showSuccess(notice.textContent);
    const url = new URL(window.location.href);
    url.searchParams.delete('success');
    window.history.replaceState(window.history.state, '', url);
  }
  function searchableCategory(select) {
    const required = select.required;
    const wrapper = document.createElement('div');
    wrapper.className = 'expense-category-search';
    const icon = document.createElement('i');
    icon.className = 'fas fa-search';
    icon.setAttribute('aria-hidden', 'true');
    const existingIcon = select.parentElement.querySelector(':scope > i');
    if (existingIcon) existingIcon.hidden = true;
    const search = document.createElement('input');
    search.type = 'text';
    search.autocomplete = 'off';
    search.required = required;
    search.placeholder = required ? 'Search or select category' : 'All Categories';
    search.setAttribute('aria-label', required ? 'Search or select expense category' : 'Search or select category filter');
    const results = document.createElement('div');
    results.className = 'expense-category-results';
    results.id = select.id + 'Results';
    results.hidden = true;
    search.setAttribute('aria-controls', results.id);
    search.setAttribute('aria-expanded', 'false');
    select.before(wrapper);
    wrapper.append(icon, search, results, select);
    select.hidden = true;
    select.required = false;
    const close = () => { results.hidden = true; search.setAttribute('aria-expanded', 'false'); };
    const sync = () => {
      search.value = select.value;
      search.setCustomValidity('');
      close();
    };
    function choose(option) {
      select.value = option.value;
      select.dispatchEvent(new Event('change', {bubbles: true}));
      search.focus();
      close();
    }
    function render(query) {
      results.replaceChildren();
      const options = Array.from(select.options).filter(option => (option.value || !required) && option.textContent.toLowerCase().includes(query));
      for (const option of options) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = option.textContent;
        button.addEventListener('click', () => choose(option));
        results.append(button);
      }
      if (!options.length) {
        const empty = document.createElement('p');
        empty.textContent = 'No matching categories. Use Add to create a category.';
        results.append(empty);
      }
      results.hidden = false;
      search.setAttribute('aria-expanded', 'true');
    }
    search.addEventListener('focus', () => render(''));
    search.addEventListener('input', () => {
      const match = Array.from(select.options).find(option => option.value && option.value.toLowerCase() === search.value.trim().toLowerCase());
      select.value = match ? match.value : '';
      search.setCustomValidity(!match && (required || search.value.trim()) ? 'Select a category from the list, or use Add to create it.' : '');
      render(search.value.trim().toLowerCase());
    });
    search.addEventListener('keydown', event => {
      if (event.key === 'Escape') close();
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        if (results.hidden) render(search.value.trim().toLowerCase());
        results.querySelector('button')?.focus();
      }
      if (event.key === 'Enter' && !results.hidden) {
        event.preventDefault();
        // An exact typed match wins over the first partial match in the list.
        const exact = select.value && Array.from(select.options).find(option => option.value === select.value);
        if (exact) choose(exact);
        else results.querySelector('button')?.click();
      }
    });
    wrapper.addEventListener('focusout', event => { if (!wrapper.contains(event.relatedTarget)) close(); });
    document.addEventListener('click', event => { if (!wrapper.contains(event.target)) close(); });
    select.addEventListener('change', sync);
    sync();
  }
  ['expenseCategory', 'expenseCategoryFilter'].forEach(id => {
    const select = document.getElementById(id);
    if (select) searchableCategory(select);
  });
  const dialog = document.querySelector('#expenseCategoryDialog');
  if (!dialog) return;
  const form = document.querySelector('#expenseCategoryForm');
  const input = document.querySelector('#newCategory');
  const error = document.querySelector('#categoryError');
  const save = document.querySelector('#saveCategoryButton');
  const categories = JSON.parse(document.querySelector('#expenseCategoriesData').textContent);
  const validate = () => {
    const name = input.value.trim();
    const duplicate = categories.some(category => category.toLocaleLowerCase() === name.toLocaleLowerCase());
    error.textContent = duplicate ? 'This category already exists. Please use a different name.' : '';
    error.hidden = !duplicate;
    input.setAttribute('aria-invalid', String(duplicate));
    save.disabled = !name || duplicate;
    return name && !duplicate;
  };
  document.querySelectorAll('[data-add-category]').forEach(button => button.addEventListener('click', () => {
    dialog.showModal();
    validate();
    input.focus();
  }));
  document.querySelectorAll('[data-close-category]').forEach(button => button.addEventListener('click', () => dialog.close()));
  input.addEventListener('input', validate);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!validate()) return;
    save.disabled = true;
    try {
      const response = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      const data = await response.json();
      if (!response.ok || !data.success) throw new Error(data.error || 'Could not add this category. Please try again.');
      categories.push(data.category);
      ['expenseCategory', 'expenseCategoryFilter'].forEach(id => {
        const option = document.createElement('option');
        option.value = data.category;
        option.textContent = data.category;
        document.getElementById(id).append(option);
      });
      document.getElementById('expenseCategory').value = data.category;
      document.getElementById('expenseCategory').dispatchEvent(new Event('change', {bubbles: true}));
      showSuccess('Category "' + data.category + '" added.');
      input.value = '';
      dialog.close();
    } catch (reason) {
      error.textContent = reason.message || 'Could not add this category. Please try again.';
      error.hidden = false;
      save.disabled = false;
    }
  });
  if (dialog.hasAttribute('data-open')) {
    dialog.showModal();
    save.disabled = true;
  }
})();
