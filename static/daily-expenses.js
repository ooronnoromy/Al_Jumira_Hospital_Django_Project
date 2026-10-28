(() => {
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
      const notice = document.getElementById('categorySuccess');
      notice.textContent = 'Category "' + data.category + '" added.';
      notice.hidden = false;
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
