from django.db import models
from django.utils import timezone
from .staff_roles import STAFF_ROLE_CHOICES


class Certificate(models.Model):
    document_type = models.CharField(max_length=16, choices=[
        ('birth', 'Birth Certificate'), ('fitness', 'Medical Fitness Certificate'),
        ('sick_leave', 'Sick Leave Certificate'),
        ('medical', 'Medical Certificate'), ('referral', 'Referral Letter')])
    patient_name = models.CharField(max_length=200)
    issued_date = models.DateField()
    details = models.JSONField(default=dict)
    created_by = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=timezone.now)

    @property
    def certificate_number(self):
        return f'AJH-C-{self.pk:06d}'

    class Meta:
        db_table = 'hospital_certificates'
        ordering = ['-id']


class Admin(models.Model):
    username = models.TextField(unique=True)
    password = models.TextField()
    email = models.TextField(unique=True, blank=True, null=True)
    class Meta: db_table = 'admins'


class Patient(models.Model):
    uhid_number = models.PositiveIntegerField(unique=True, null=True, blank=True, editable=False)
    daily_patient_id = models.IntegerField(blank=True, null=True)
    name = models.TextField()
    age = models.IntegerField()
    gender = models.TextField()
    phone = models.TextField()
    email = models.TextField(blank=True, null=True)
    dob = models.TextField()
    blood_group = models.TextField()
    address = models.TextField()
    emergency_contact_name = models.TextField(blank=True, null=True)
    emergency_contact_phone = models.TextField(blank=True, null=True)
    medical_history = models.TextField(blank=True, null=True)
    created_at = models.TextField(blank=True, null=True)
    age_unit = models.TextField(default='Y', blank=True, null=True)
    serial_no = models.TextField(blank=True, null=True)
    patient_status = models.TextField(blank=True, null=True)
    doctor_name = models.TextField(blank=True, null=True)
    doctor_designation = models.TextField(blank=True, null=True)
    referer_name = models.TextField(blank=True, null=True)
    doctor_fee = models.FloatField(default=0, blank=True, null=True)
    doctor_paid_amount = models.FloatField(default=0, blank=True, null=True)
    doctor_due_amount = models.FloatField(default=0, blank=True, null=True)
    doctor_payment_method = models.TextField(default='Cash', db_default='Cash')
    source_patient_id = models.IntegerField(blank=True, null=True)
    served_by = models.TextField(default='Admin')
    class Meta: db_table = 'patients'

    def save(self, *args, **kwargs):
        if self._state.adding:
            from django.db import transaction
            from care.models import WriteLock
            from .patient_identity import allocate_uhid_number
            using = kwargs.get('using') or self._state.db or 'default'
            with transaction.atomic(using=using):
                WriteLock.objects.using(using).get_or_create(pk=1)
                WriteLock.objects.using(using).select_for_update().get(pk=1)
                if not self.source_patient_id and self.uhid_number is None:
                    self.uhid_number = allocate_uhid_number(using)
                result = super().save(*args, **kwargs)
                from .patient_identity import invalidate_identity_map
                invalidate_identity_map()
                return result
        return super().save(*args, **kwargs)


class PatientUhidCounter(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'patient_uhid_counter'


class User(models.Model):
    username = models.TextField(unique=True)
    password = models.TextField()
    email = models.TextField(unique=True, blank=True, null=True)
    staff_role = models.CharField(max_length=32, choices=STAFF_ROLE_CHOICES, default='user', db_default='user')
    class Meta: db_table = 'users'


class UserPermission(models.Model):
    user = models.ForeignKey(User, models.CASCADE, db_column='user_id')
    page_key = models.TextField()
    class Meta:
        db_table = 'user_permissions'
        constraints = [models.UniqueConstraint(fields=['user', 'page_key'], name='uniq_user_page_key')]


class AppMigration(models.Model):
    migration_key = models.TextField(primary_key=True)
    applied_at = models.TextField()
    class Meta: db_table = 'app_migrations'


class Doctor(models.Model):
    name = models.TextField()
    phone = models.TextField()
    email = models.TextField()
    specialization = models.TextField()
    designation = models.TextField(blank=True, null=True)
    department = models.TextField()
    license_number = models.TextField()
    availability = models.TextField()
    experience = models.IntegerField()
    room_number = models.TextField()
    consultation_fee = models.FloatField(default=0, db_default=0)
    is_active = models.IntegerField(default=1, db_default=1)
    class Meta: db_table = 'doctors'


class PathologyPrintSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    left_name = models.CharField(max_length=150, blank=True, default='')
    left_designation = models.CharField(max_length=250, blank=True, default='')
    left_details = models.TextField(blank=True, default='')
    left_signature_data = models.TextField(blank=True, default='')
    right_name = models.CharField(max_length=150, blank=True, default='Authorized Signatory')
    right_designation = models.CharField(max_length=250, blank=True, default='Laboratory Department')
    right_details = models.TextField(blank=True, default='AL-JUMIRA HOSPITAL')
    right_signature_data = models.TextField(blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pathology_print_settings'


class DoctorSignature(models.Model):
    doctor = models.OneToOneField(Doctor, on_delete=models.CASCADE, related_name='prescription_signature')
    image_data = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'doctor_signatures'


class Service(models.Model):
    name = models.TextField()
    type = models.TextField()
    price = models.FloatField()
    sample_type = models.TextField(blank=True, null=True)
    test_category = models.TextField(blank=True, null=True)
    unit = models.TextField(blank=True, null=True)
    reference_ranges = models.TextField(blank=True, null=True)
    is_active = models.IntegerField(default=1, db_default=1)
    class Meta: db_table = 'services'


class DoctorFeeDueCollection(models.Model):
    patient = models.ForeignKey(Patient, models.DO_NOTHING, db_column='patient_id')
    previous_due = models.FloatField()
    collection_amount = models.FloatField(default=0)
    discount_amount = models.FloatField(default=0)
    remaining_due = models.FloatField(default=0)
    payment_method = models.TextField(default='Cash')
    note = models.TextField(blank=True, null=True)
    collected_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'doctor_fee_due_collections'


class PatientVisitReturn(models.Model):
    return_no = models.TextField(unique=True)
    patient = models.OneToOneField(Patient, models.DO_NOTHING, db_column='patient_id')
    patient_uhid = models.IntegerField(blank=True, null=True)
    ticket_no = models.IntegerField(blank=True, null=True)
    patient_name = models.TextField()
    phone = models.TextField(blank=True, null=True)
    doctor_name = models.TextField(blank=True, null=True)
    doctor_fee = models.FloatField(default=0)
    refund_amount = models.FloatField(default=0)
    reason = models.TextField(blank=True, null=True)
    return_date = models.TextField()
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'patient_visit_returns'


class TestOrder(models.Model):
    patient = models.ForeignKey(Patient, models.DO_NOTHING, db_column='patient_id', blank=True, null=True)
    service = models.ForeignKey(Service, models.DO_NOTHING, db_column='service_id', blank=True, null=True)
    test_date = models.TextField(blank=True, null=True)
    class Meta: db_table = 'test_orders'


class PrescriptionMedicine(models.Model):
    name = models.CharField(max_length=200)
    name_key = models.CharField(max_length=400, unique=True, editable=False)
    generic_name = models.CharField(max_length=200, blank=True)
    strength = models.CharField(max_length=80, blank=True)
    dosage_form = models.CharField(max_length=80, blank=True)
    manufacturer = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.name = ' '.join(self.name.split())
        self.name_key = self.name.casefold()
        super().save(*args, **kwargs)

    class Meta:
        db_table = 'Mediciens'
        ordering = ['name', 'id']


class DoctorPrescription(models.Model):
    prescription_no = models.TextField(unique=True)
    prescription_date = models.TextField()
    patient = models.ForeignKey(Patient, models.DO_NOTHING, db_column='patient_id')
    doctor = models.ForeignKey(Doctor, models.DO_NOTHING, db_column='doctor_id')
    vitals_json = models.TextField(blank=True, null=True)
    clinical_json = models.TextField(blank=True, null=True)
    medicines_json = models.TextField(blank=True, null=True)
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'doctor_prescriptions'


class DoctorPrescriptionDraft(models.Model):
    patient = models.OneToOneField(Patient, models.DO_NOTHING, db_column='patient_id')
    doctor = models.ForeignKey(Doctor, models.DO_NOTHING, db_column='doctor_id', blank=True, null=True)
    draft_json = models.TextField()
    updated_by = models.TextField(blank=True, null=True)
    updated_at = models.TextField()
    class Meta: db_table = 'doctor_prescription_drafts'


class TestBill(models.Model):
    parent_bill = models.ForeignKey('self', models.PROTECT, null=True, blank=True, related_name='additional_bills')
    invoice_no = models.TextField(unique=True)
    patient = models.ForeignKey(Patient, models.DO_NOTHING, db_column='patient_id')
    doctor_name = models.TextField(blank=True, null=True)
    referred_by = models.TextField(blank=True, null=True)
    sample_status = models.TextField(blank=True, null=True)
    delivery_time = models.TextField(blank=True, null=True)
    subtotal = models.FloatField(default=0)
    discount_amount = models.FloatField(default=0)
    total_amount = models.FloatField(default=0)
    received_amount = models.FloatField(default=0)
    due_amount = models.FloatField(default=0)
    change_amount = models.FloatField(default=0)
    payment_method = models.TextField(blank=True, null=True)
    remarks = models.TextField(blank=True, null=True)
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'test_bills'


class TestBillItem(models.Model):
    test_bill = models.ForeignKey(TestBill, models.CASCADE, db_column='test_bill_id')
    service = models.ForeignKey(Service, models.DO_NOTHING, db_column='service_id', blank=True, null=True)
    test_name = models.TextField()
    price = models.FloatField(default=0)
    result_value = models.TextField(blank=True, null=True)
    result_note = models.TextField(blank=True, null=True)
    result_updated_at = models.TextField(blank=True, null=True)
    result_updated_by = models.TextField(blank=True, null=True)
    result_printed_at = models.TextField(blank=True, null=True)
    result_printed_by = models.TextField(blank=True, null=True)
    result_print_count = models.PositiveIntegerField(default=0, db_default=0)
    class Meta: db_table = 'test_bill_items'


class TestBillReturn(models.Model):
    return_no = models.TextField(unique=True)
    test_bill = models.OneToOneField(TestBill, models.DO_NOTHING, db_column='test_bill_id')
    invoice_no = models.TextField()
    patient_id = models.IntegerField()
    patient_uhid = models.IntegerField(blank=True, null=True)
    ticket_no = models.IntegerField(blank=True, null=True)
    patient_name = models.TextField()
    phone = models.TextField(blank=True, null=True)
    original_subtotal = models.FloatField(default=0)
    original_discount_amount = models.FloatField(default=0)
    original_total_amount = models.FloatField(default=0)
    original_received_amount = models.FloatField(default=0)
    original_due_amount = models.FloatField(default=0)
    refund_amount = models.FloatField(default=0)
    reason = models.TextField(blank=True, null=True)
    return_date = models.TextField()
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'test_bill_returns'


class Bill(models.Model):
    patient = models.ForeignKey(Patient, models.DO_NOTHING, db_column='patient_id', blank=True, null=True)
    created_by = models.IntegerField(blank=True, null=True)
    total_amount = models.FloatField(default=0, blank=True, null=True)
    created_at = models.TextField(blank=True, null=True)
    class Meta: db_table = 'bills'


class BillItem(models.Model):
    bill = models.ForeignKey(Bill, models.DO_NOTHING, db_column='bill_id', blank=True, null=True)
    service = models.ForeignKey(Service, models.DO_NOTHING, db_column='service_id', blank=True, null=True)
    quantity = models.IntegerField(blank=True, null=True)
    price = models.FloatField(blank=True, null=True)
    class Meta: db_table = 'bill_items'


class Admission(models.Model):
    patient = models.ForeignKey(Patient, models.DO_NOTHING, db_column='patient_id')
    doctor = models.ForeignKey(Doctor, models.DO_NOTHING, db_column='doctor_id', blank=True, null=True)
    admission_date = models.TextField()
    ward = models.TextField()
    room_number = models.TextField(blank=True, null=True)
    bed_number = models.TextField()
    admission_fee = models.FloatField(default=0)
    guardian_name = models.TextField(blank=True, null=True)
    guardian_relation = models.TextField(blank=True, null=True)
    reason = models.TextField()
    notes = models.TextField(blank=True, null=True)
    status = models.TextField(default='Admitted')
    discharged_at = models.TextField(blank=True, null=True)
    created_by = models.IntegerField(blank=True, null=True)
    admitted_by = models.TextField(default='Admin')
    created_at = models.TextField()
    class Meta: db_table = 'admissions'


class InpatientRound(models.Model):
    admission = models.ForeignKey(Admission, models.CASCADE, db_column='admission_id')
    doctor = models.ForeignKey(Doctor, models.DO_NOTHING, db_column='doctor_id', blank=True, null=True)
    round_date = models.TextField()
    round_time = models.TextField(blank=True, null=True)
    blood_pressure = models.TextField(blank=True, null=True)
    temperature = models.TextField(blank=True, null=True)
    pulse = models.TextField(blank=True, null=True)
    respiratory_rate = models.TextField(blank=True, null=True)
    spo2 = models.TextField(blank=True, null=True)
    clinical_observation = models.TextField()
    assessment = models.TextField(blank=True, null=True)
    care_plan = models.TextField(blank=True, null=True)
    doctor_name = models.TextField(blank=True, null=True)
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta:
        db_table = 'inpatient_rounds'
        ordering = ['-id']


class InpatientMedication(models.Model):
    admission = models.ForeignKey(Admission, models.CASCADE, db_column='admission_id')
    medicine_name = models.TextField()
    dose = models.TextField()
    route = models.TextField(default='Oral')
    frequency = models.TextField()
    duration = models.TextField(blank=True, null=True)
    start_date = models.TextField()
    instructions = models.TextField(blank=True, null=True)
    status = models.TextField(default='Active')
    prescribed_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta:
        db_table = 'inpatient_medications'
        ordering = ['-id']


class InpatientTestOrder(models.Model):
    admission = models.ForeignKey(Admission, models.CASCADE, db_column='admission_id')
    service = models.ForeignKey(Service, models.DO_NOTHING, db_column='service_id', blank=True, null=True)
    test_name = models.TextField()
    priority = models.TextField(default='Routine')
    clinical_note = models.TextField(blank=True, null=True)
    status = models.TextField(default='Ordered')
    ordered_by = models.TextField(blank=True, null=True)
    ordered_at = models.TextField()
    class Meta:
        db_table = 'inpatient_test_orders'
        ordering = ['-id']


class DischargeBill(models.Model):
    admission = models.OneToOneField(Admission, models.DO_NOTHING, db_column='admission_id')
    patient = models.ForeignKey(Patient, models.DO_NOTHING, db_column='patient_id')
    patient_uhid = models.IntegerField(blank=True, null=True)
    bill_no = models.TextField()
    admission_date = models.TextField(blank=True, null=True)
    discharge_date = models.TextField(blank=True, null=True)
    stay_days = models.IntegerField(default=1)
    bed_charge = models.FloatField(default=0)
    doctor_fee = models.FloatField(default=0)
    medicine_charge = models.FloatField(default=0)
    pathology_charge = models.FloatField(default=0)
    service_charge = models.FloatField(default=0)
    other_charge = models.FloatField(default=0)
    total_amount = models.FloatField(default=0)
    discount = models.FloatField(default=0)
    gross_amount = models.FloatField(default=0)
    paid_amount = models.FloatField(default=0)
    due_amount = models.FloatField(default=0)
    change_amount = models.FloatField(default=0)
    remarks = models.TextField(blank=True, null=True)
    prepared_by = models.TextField(blank=True, null=True)
    payment_method = models.TextField(default='Cash')
    created_at = models.TextField()
    updated_at = models.TextField()
    class Meta: db_table = 'discharge_bills'


class DutyRecord(models.Model):
    staff_role = models.TextField()
    doctor = models.ForeignKey(Doctor, models.DO_NOTHING, db_column='doctor_id', blank=True, null=True)
    staff_name = models.TextField()
    duty_date = models.TextField()
    shift = models.TextField()
    ward = models.TextField()
    round_completed = models.IntegerField(default=0)
    notes = models.TextField(blank=True, null=True)
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'duty_records'


class DailyExpense(models.Model):
    expense_date = models.TextField()
    category = models.TextField()
    description = models.TextField(blank=True, null=True)
    vendor = models.TextField(blank=True, null=True)
    amount = models.FloatField()
    payment_method = models.TextField(default='Cash')
    note = models.TextField(blank=True, null=True)
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'daily_expenses'


class ExpenseCategory(models.Model):
    name = models.TextField(unique=True)
    created_at = models.TextField()
    class Meta: db_table = 'expense_categories'


class PatientQueueState(models.Model):
    doctor = models.ForeignKey(Doctor, models.DO_NOTHING, db_column='doctor_id')
    queue_date = models.TextField()
    current_patient = models.ForeignKey(Patient, models.DO_NOTHING, db_column='current_patient_id', blank=True, null=True)
    current_ticket_no = models.IntegerField(blank=True, null=True)
    updated_by = models.TextField(blank=True, null=True)
    updated_at = models.TextField()
    class Meta:
        db_table = 'patient_queue_state'
        constraints = [models.UniqueConstraint(fields=['doctor', 'queue_date'], name='uniq_doctor_queue_date')]


class MedicineTransaction(models.Model):
    medicine_name = models.TextField()
    batch_no = models.TextField()
    unit_type = models.TextField(default='strip')
    transaction_type = models.TextField()
    quantity = models.IntegerField()
    price = models.FloatField()
    transaction_date = models.TextField()
    note = models.TextField(blank=True, null=True)
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'medicine_transactions'


class MedicineSupplier(models.Model):
    name = models.CharField(max_length=200)
    name_key = models.CharField(max_length=200, unique=True)


class MedicinePurchase(models.Model):
    supplier = models.ForeignKey(MedicineSupplier, models.PROTECT)
    stock_entry = models.OneToOneField(MedicineTransaction, models.PROTECT)
    box_quantity = models.PositiveIntegerField(default=0)
    strip_quantity = models.PositiveIntegerField(default=0)
    strips_per_box = models.PositiveIntegerField(default=1)
    box_price = models.DecimalField(max_digits=14, decimal_places=2)
    purchase_amount = models.DecimalField(max_digits=14, decimal_places=2)


class MedicineSupplierPayment(models.Model):
    supplier = models.ForeignKey(MedicineSupplier, models.PROTECT)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    payment_date = models.DateField()
    note = models.TextField(blank=True)
    created_by = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class MedicineSale(models.Model):
    invoice_no = models.TextField(unique=True)
    customer_name = models.TextField()
    customer_phone = models.TextField(blank=True, null=True)
    customer_address = models.TextField(blank=True, null=True)
    subtotal = models.FloatField(default=0)
    discount_type = models.TextField(default='flat')
    discount_value = models.FloatField(default=0)
    discount_amount = models.FloatField(default=0)
    tax_type = models.TextField(default='none')
    tax_value = models.FloatField(default=0)
    tax_amount = models.FloatField(default=0)
    delivery_cost = models.FloatField(default=0)
    grand_total = models.FloatField(default=0)
    received_amount = models.FloatField(default=0)
    due_amount = models.FloatField(default=0)
    change_amount = models.FloatField(default=0)
    payment_type = models.TextField(default='Cash')
    sale_date = models.TextField()
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'medicine_sales'


class MedicineSaleItem(models.Model):
    sale = models.ForeignKey(MedicineSale, models.DO_NOTHING, db_column='sale_id')
    medicine_name = models.TextField()
    batch_no = models.TextField()
    unit_type = models.TextField()
    quantity = models.IntegerField()
    unit_price = models.FloatField()
    discount = models.FloatField(default=0)
    line_total = models.FloatField(default=0)
    stock_unit_type = models.TextField(default='', db_default='')
    stock_units_per_item = models.PositiveIntegerField(default=1, db_default=1)
    class Meta: db_table = 'medicine_sale_items'


class MedicineReturn(models.Model):
    return_no = models.TextField(unique=True)
    sale = models.ForeignKey(MedicineSale, models.DO_NOTHING, db_column='sale_id')
    invoice_no = models.TextField()
    customer_name = models.TextField()
    customer_phone = models.TextField(blank=True, null=True)
    reason = models.TextField(blank=True, null=True)
    subtotal = models.FloatField(default=0)
    discount_amount = models.FloatField(default=0)
    refund_amount = models.FloatField(default=0)
    return_date = models.TextField()
    created_by = models.TextField(blank=True, null=True)
    created_at = models.TextField()
    class Meta: db_table = 'medicine_returns'


class MedicineReturnItem(models.Model):
    return_record = models.ForeignKey(MedicineReturn, models.DO_NOTHING, db_column='return_id')
    sale_item = models.ForeignKey(MedicineSaleItem, models.DO_NOTHING, db_column='sale_item_id')
    medicine_name = models.TextField()
    batch_no = models.TextField()
    unit_type = models.TextField()
    quantity = models.IntegerField()
    unit_price = models.FloatField()
    discount = models.FloatField(default=0)
    line_total = models.FloatField(default=0)
    class Meta: db_table = 'medicine_return_items'


class Log(models.Model):
    user_id = models.IntegerField(blank=True, null=True)
    role = models.TextField()
    actor_name = models.TextField(blank=True, null=True)
    patient_id = models.IntegerField(blank=True, null=True)
    action = models.TextField(blank=True, null=True)
    timestamp = models.TextField(blank=True, null=True)
    class Meta: db_table = 'logs'


class DueSettlement(models.Model):
    """Immutable payment/discount event for pathology and discharge balances."""
    source = models.CharField(max_length=16, choices=[('pathology', 'Pathology'), ('discharge', 'Discharge')])
    source_id = models.PositiveIntegerField()
    previous_due = models.DecimalField(max_digits=14, decimal_places=2)
    collection_amount = models.DecimalField(max_digits=14, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2)
    remaining_due = models.DecimalField(max_digits=14, decimal_places=2)
    payment_method = models.CharField(max_length=16)
    note = models.TextField(blank=True)
    collected_by = models.TextField()
    created_at = models.TextField()
    class Meta:
        db_table = 'due_settlements'
        indexes = [models.Index(fields=['source', 'source_id'], name='settlement_source_idx')]


class Employee(models.Model):
    STATUS_CHOICES = [('active', 'Active'), ('leave', 'On leave'), ('inactive', 'Inactive'), ('resigned', 'Resigned')]
    full_name = models.CharField(max_length=150)
    designation = models.CharField(max_length=120)
    department = models.CharField(max_length=120)
    phone = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    gender = models.CharField(max_length=20, blank=True, choices=[('female', 'Female'), ('male', 'Male'), ('other', 'Other')])
    date_of_birth = models.DateField(blank=True, null=True)
    blood_group = models.CharField(max_length=3, blank=True, choices=[(v, v) for v in ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-')])
    national_id = models.CharField('National ID / passport', max_length=60, blank=True)
    address = models.TextField(blank=True, max_length=2000)
    permanent_address = models.TextField(blank=True, max_length=2000)
    joining_date = models.DateField()
    employment_type = models.CharField(max_length=20, default='full_time', choices=[('full_time', 'Full time'), ('part_time', 'Part time'), ('contract', 'Contract'), ('intern', 'Internship')])
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    qualifications = models.TextField(blank=True, max_length=3000)
    experience = models.TextField(blank=True, max_length=3000)
    emergency_name = models.CharField('Emergency contact name', max_length=150, blank=True)
    emergency_relationship = models.CharField('Relationship', max_length=80, blank=True)
    emergency_phone = models.CharField('Emergency contact phone', max_length=30, blank=True)
    notes = models.TextField(blank=True, max_length=3000)
    photo_data = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'employees'
        ordering = ['full_name', 'pk']
        indexes = [models.Index(fields=['status', 'department'], name='employee_status_dept_idx')]

    @property
    def employee_code(self):
        return f'EMP-{self.pk:05d}' if self.pk else 'Assigned after saving'


class PrescriptionShortcut(models.Model):
    """A doctor's one-click prescription template, or a saved quick phrase for one note field.

    kind='template': name + data_json {fields: {...}, medicines: [...]}.
    kind='phrase':   name is the phrase text, data_json {field: '<form field id>'}.
    Owned by the account that created it; shared templates are visible to every doctor.
    """
    KIND_CHOICES = [('template', 'Template'), ('phrase', 'Quick phrase')]
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default='template')
    name = models.CharField(max_length=200)
    data_json = models.TextField(default='{}')
    owner_role = models.CharField(max_length=16)
    owner_id = models.IntegerField()
    owner_name = models.TextField(blank=True, default='')
    is_shared = models.BooleanField(default=False)
    use_count = models.PositiveIntegerField(default=0)
    created_at = models.TextField()
    updated_at = models.TextField()

    class Meta:
        db_table = 'prescription_shortcuts'
        indexes = [models.Index(fields=['owner_role', 'owner_id', 'kind'], name='rx_shortcut_owner_idx')]


class Ward(models.Model):
    KIND_CHOICES = [('general', 'General ward'), ('cabin', 'Cabin'), ('icu', 'ICU'), ('nicu', 'NICU'),
                    ('maternity', 'Maternity'), ('other', 'Other')]
    name = models.CharField(max_length=80, unique=True)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='general')
    floor = models.CharField(max_length=40, blank=True)
    daily_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'wards'
        ordering = ['sort_order', 'name', 'pk']


class Bed(models.Model):
    """A bed on the Bed Board. Occupancy is read from admissions, never stored here."""
    STATUS_CHOICES = [('ready', 'Ready'), ('cleaning', 'Cleaning'), ('maintenance', 'Maintenance'), ('reserved', 'Reserved')]
    ward = models.ForeignKey(Ward, models.PROTECT, related_name='beds')
    # The same text admissions store in room_number ("Bed No" on the admission form).
    label = models.CharField(max_length=40, unique=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ready')
    reserved_for = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=200, blank=True)
    # Hospital-local "YYYY-MM-DD HH:MM:SS", compared with admissions.discharged_at.
    ready_since = models.CharField(max_length=19)
    updated_at = models.CharField(max_length=19)
    updated_by = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = 'beds'
        ordering = ['ward__sort_order', 'ward__name', 'sort_order', 'label']


class BedEvent(models.Model):
    bed = models.ForeignKey(Bed, models.CASCADE, related_name='events')
    action = models.CharField(max_length=30)
    detail = models.CharField(max_length=255, blank=True)
    admission_id = models.IntegerField(blank=True, null=True)
    actor = models.CharField(max_length=150, blank=True)
    created_at = models.CharField(max_length=19)

    class Meta:
        db_table = 'bed_events'
        ordering = ['-created_at', '-pk']


class HeldTestBill(models.Model):
    """A pathology bill parked at the billing desk ("Hold") so staff can serve another
    patient and resume it later from any computer. Not a financial record until it is
    resumed and saved as a TestBill; rows are closed (resumed/discarded), never deleted."""
    STATUS_CHOICES = [('held', 'Held'), ('resumed', 'Resumed'), ('discarded', 'Discarded')]
    DISCOUNT_SOURCES = [('flat', 'Flat amount'), ('percentage', 'Percentage')]

    patient = models.ForeignKey(Patient, models.SET_NULL, null=True, blank=True, related_name='held_test_bills')
    patient_name = models.CharField(max_length=200, blank=True)
    test_ids = models.JSONField(default=list)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount_source = models.CharField(max_length=16, choices=DISCOUNT_SOURCES, default='flat')
    discount_value = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    received_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=16, default='Cash')
    referred_by = models.CharField(max_length=200, blank=True)
    note = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='held')
    held_by = models.CharField(max_length=150, blank=True)
    held_at = models.DateTimeField(default=timezone.now)
    closed_by = models.CharField(max_length=150, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'held_test_bills'
        ordering = ['-held_at', '-pk']
        indexes = [models.Index(fields=['status', 'held_at'], name='held_bill_status_idx')]


class RefundRequest(models.Model):
    """A refund waiting for an administrator (refund_approvals.py). Nothing is returned until an
    approved request is paid out; rows are closed (rejected/paid/cancelled), never deleted.
    object_id is the test bill, the visit (patients row) or the medicine sale, by kind."""
    KINDS = [('test', 'Test bill'), ('visit', 'Doctor visit'), ('medicine', 'Medicine')]
    STATUS_CHOICES = [('pending', 'Waiting'), ('approved', 'Approved'), ('rejected', 'Rejected'),
                      ('paid', 'Paid'), ('cancelled', 'Cancelled')]
    OPEN = ('pending', 'approved')

    kind = models.CharField(max_length=16, choices=KINDS)
    object_id = models.PositiveIntegerField()
    reference = models.CharField(max_length=100)
    person_name = models.CharField(max_length=200, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    items = models.JSONField(default=list, blank=True)
    # What the bill looked like when asked: a changed bill needs a new request.
    bill_state = models.TextField(blank=True)
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='pending')
    requested_by_id = models.IntegerField(null=True, blank=True)
    requested_by_role = models.CharField(max_length=16, blank=True)
    requested_by = models.CharField(max_length=150, blank=True)
    requested_at = models.DateTimeField(default=timezone.now)
    decided_by = models.CharField(max_length=150, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    closed_by = models.CharField(max_length=150, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    return_no = models.CharField(max_length=50, blank=True)

    class Meta:
        db_table = 'refund_requests'
        ordering = ['-requested_at', '-pk']
        indexes = [models.Index(fields=['status', 'requested_at'], name='refund_req_status_idx')]
        constraints = [models.UniqueConstraint(fields=['kind', 'object_id'], name='refund_req_one_open',
                                               condition=models.Q(status__in=('pending', 'approved')))]
