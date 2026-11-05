(() => {
const medicineToggle = document.getElementById('medicineToggle');
const medicineMenu = document.getElementById('medicineMenu');
const adminBtn = document.getElementById('adminBtn');
const adminDropdown = document.getElementById('adminDropdown');
const chevron = document.querySelector('.chevron');
if (medicineToggle && medicineMenu) medicineToggle.addEventListener('click', function () {
	medicineMenu.classList.toggle('open');
	medicineToggle.setAttribute('aria-expanded', medicineMenu.classList.contains('open'));
});
if (adminBtn && adminDropdown) adminBtn.addEventListener('click', function () {
	adminDropdown.classList.toggle('show');
	if (chevron) chevron.classList.toggle('rotate');
});

const purchaseEditModal = document.getElementById('purchaseEditModal');
const paymentEditModal = document.getElementById('paymentEditModal');
const purchaseEditForm = document.getElementById('purchaseEditForm');
const paymentEditForm = document.getElementById('paymentEditForm');
const paymentsPage = document.getElementById('medicinePayments');
const purchaseEditUrl = paymentsPage.dataset.purchaseEditUrl;
const paymentEditUrl = paymentsPage.dataset.paymentEditUrl;
const supplierAccountDues = JSON.parse(paymentsPage.dataset.supplierDues);
const paymentSupplierInput = document.querySelector('.supplier-payment-form input[name="supplier"]');
const supplierPaymentAmount = document.getElementById('supplierPaymentAmount');
const supplierDiscountAmount = document.getElementById('supplierDiscountAmount');
const autoSupplierDiscount = document.getElementById('autoSupplierDiscount');
const selectedSupplierDue = document.getElementById('selectedSupplierDue');
const supplierRemainingDue = document.getElementById('supplierRemainingDue');
const supplierPaymentForm = document.querySelector('.supplier-payment-form');
let lastSupplierName = '';

function normalizedSupplierName(value) {
	return String(value || '').trim().replace(/\s+/g, ' ').toLowerCase();
}

function selectedDueAmount() {
	const supplierName = normalizedSupplierName(paymentSupplierInput.value);
	const account = supplierAccountDues.find(function (item) {
		return normalizedSupplierName(item.supplier) === supplierName;
	});
	return account ? Number(account.due_amount || 0) : 0;
}

function updateAutomaticDiscount() {
	const supplierName = normalizedSupplierName(paymentSupplierInput.value);
	if (supplierName !== lastSupplierName) {
		supplierDiscountAmount.value = '0.00';
		lastSupplierName = supplierName;
	}
	const due = selectedDueAmount();
	const payment = Math.max(Number(supplierPaymentAmount.value || 0), 0);
	if (autoSupplierDiscount.checked) {
		const automaticDiscount = payment > 0 ? Math.max(due - payment, 0) : 0;
		supplierDiscountAmount.value = automaticDiscount.toFixed(2);
	}
	const discount = Math.max(Number(supplierDiscountAmount.value || 0), 0);
	const remaining = Math.max(due - payment - discount, 0);
	supplierDiscountAmount.readOnly = autoSupplierDiscount.checked;
	selectedSupplierDue.textContent = 'Tk ' + due.toFixed(2);
	supplierRemainingDue.textContent = 'Tk ' + remaining.toFixed(2);
	const hasSupplier = supplierAccountDues.some(item => normalizedSupplierName(item.supplier) === supplierName);
	paymentSupplierInput.setCustomValidity(hasSupplier || !supplierName ? '' : 'Choose a supplier with a recorded purchase.');
	const exceedsDue = Math.round((payment + discount) * 100) > Math.round(due * 100);
	supplierPaymentAmount.setCustomValidity(exceedsDue ? 'Payment plus discount exceeds the current supplier due.' : '');
}

paymentSupplierInput.addEventListener('input', updateAutomaticDiscount);
paymentSupplierInput.addEventListener('change', updateAutomaticDiscount);
supplierPaymentAmount.addEventListener('input', updateAutomaticDiscount);
supplierDiscountAmount.addEventListener('input', updateAutomaticDiscount);
autoSupplierDiscount.addEventListener('change', updateAutomaticDiscount);
updateAutomaticDiscount();
supplierPaymentForm.addEventListener('submit', function (event) {
	updateAutomaticDiscount();
	if (Number(supplierPaymentAmount.value || 0) + Number(supplierDiscountAmount.value || 0) <= 0) {
		supplierPaymentAmount.setCustomValidity('Enter a payment or discount greater than zero.');
	}
	if (!supplierPaymentForm.reportValidity()) event.preventDefault();
});

function openPaymentModal(modal) {
	modal.showModal();
	document.body.classList.add('payment-modal-open');
}

function closePaymentModals() {
	purchaseEditModal.close();
	paymentEditModal.close();
	document.body.classList.remove('payment-modal-open');
}

document.querySelectorAll('.purchase-edit-btn').forEach(function (button) {
	button.addEventListener('click', function () {
		purchaseEditForm.action = purchaseEditUrl.replace('/0/edit', '/' + button.dataset.id + '/edit');
		document.getElementById('editPurchaseMedicine').value = button.dataset.medicine;
		document.getElementById('editPurchaseSupplier').value = button.dataset.supplier;
		document.getElementById('editPurchaseBatch').value = button.dataset.batch;
		document.getElementById('editPurchaseBoxes').value = button.dataset.boxes;
		document.getElementById('editPurchaseLooseStrips').value = button.dataset.looseStrips;
		document.getElementById('editPurchaseStrips').value = button.dataset.strips;
		document.getElementById('editPurchaseStripPrice').value = button.dataset.stripPrice;
		document.getElementById('editPurchaseBoxPrice').value = button.dataset.boxPrice;
		document.getElementById('editPurchaseAmount').value = button.dataset.purchase;
		document.getElementById('editPurchaseDate').value = button.dataset.date;
		openPaymentModal(purchaseEditModal);
	});
});

document.querySelectorAll('.payment-edit-btn').forEach(function (button) {
	button.addEventListener('click', function () {
		paymentEditForm.action = paymentEditUrl.replace('/0/edit', '/' + button.dataset.id + '/edit');
		document.getElementById('editPaymentSupplier').value = button.dataset.supplier;
		document.getElementById('editPaymentAmount').value = button.dataset.amount;
		document.getElementById('editPaymentDiscount').value = button.dataset.discount;
		document.getElementById('editPaymentDate').value = button.dataset.date;
		document.getElementById('editPaymentNote').value = button.dataset.note;
		openPaymentModal(paymentEditModal);
	});
});

document.querySelectorAll('[data-close-payment-modal]').forEach(function (button) {
	button.addEventListener('click', closePaymentModals);
});

[purchaseEditModal, paymentEditModal].forEach(function (modal) {
    modal.addEventListener('close', function () {
        if (!purchaseEditModal.open && !paymentEditModal.open) document.body.classList.remove('payment-modal-open');
    });
    modal.addEventListener('click', function (event) {
        if (event.target === modal) closePaymentModals();
    });
});
})();
