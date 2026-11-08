import json

from django.db import migrations

DEFAULT_FAQ = [
    {'q': 'কীভাবে অনলাইনে অ্যাপয়েন্টমেন্ট নেব?',
     'a': '"Book Appointment" বোতামে ক্লিক করে গর্ভবতী (Pregnant) বা বন্ধ্যত্ব (Infertility) পরামর্শ বেছে নিন। তারপর ডাক্তার, তারিখ ও সময় নির্বাচন করে রোগীর তথ্য দিন। কোনো অ্যাকাউন্ট খোলার প্রয়োজন নেই।'},
    {'q': 'গর্ভবতী ও বন্ধ্যত্ব রোগীদের সেশন কখন?',
     'a': 'গর্ভবতী মায়েদের জন্য সকালের সেশন এবং বন্ধ্যত্ব পরামর্শের জন্য সন্ধ্যার সেশন। প্রতিটি ডাক্তারের সময় আলাদা হতে পারে—বুকিং পেজের ক্যালেন্ডারে খালি তারিখ ও সময় দেখুন।'},
    {'q': 'পরামর্শ ফি কীভাবে পরিশোধ করব?',
     'a': 'অনলাইনে কোনো টাকা দিতে হয় না। পরামর্শ ফি হাসপাতালে এসে পরিশোধ করবেন।'},
    {'q': 'সিরিয়াল নম্বর ও রসিদ কোথায় পাব?',
     'a': 'বুকিং নিশ্চিত হলেই সিরিয়াল নম্বর ও QR কোডসহ রসিদ দেখানো হয়। রসিদটি ডাউনলোড বা প্রিন্ট করে রাখুন এবং ভিজিটের দিন সঙ্গে আনুন।'},
    {'q': 'অ্যাপয়েন্টমেন্ট বাতিল করব কীভাবে?',
     'a': '"My Appointments" পেজ থেকে নির্ধারিত সময়ের আগে অ্যাপয়েন্টমেন্ট বাতিল করতে পারবেন। কোনো সমস্যা হলে হাসপাতালে ফোন করুন।'},
    {'q': 'অন্য কারো জন্য কি অ্যাপয়েন্টমেন্ট নিতে পারব?',
     'a': 'হ্যাঁ। বুকিংয়ের সময় রোগীর নাম, বয়স, ফোন নম্বর ও ঠিকানা লিখে দিন।'},
    {'q': 'ভিজিটের দিন কী সঙ্গে আনব?',
     'a': 'অ্যাপয়েন্টমেন্টের রসিদ, আগের প্রেসক্রিপশন ও পরীক্ষার রিপোর্ট সঙ্গে আনুন এবং নির্ধারিত সময়ের ১৫ মিনিট আগে আসুন।'},
    {'q': 'হাসপাতালটি কোথায়?',
     'a': 'মিল্ক ভিটা রোড, দেওলা, আশা অফিসের পাশে, নতুন বাস টার্মিনাল, টাঙ্গাইল। ওয়েবসাইটে ঠিকানার উপর ক্লিক করলে Google Maps-এ পথ দেখতে পাবেন।'},
]


def add_faq(apps, schema_editor):
    Setting = apps.get_model('care', 'ClinicSetting')
    Setting.objects.using(schema_editor.connection.alias).get_or_create(
        key='faq_items', defaults={'value': json.dumps(DEFAULT_FAQ, ensure_ascii=False)})


def remove_faq(apps, schema_editor):
    apps.get_model('care', 'ClinicSetting').objects.using(schema_editor.connection.alias).filter(key='faq_items').delete()


class Migration(migrations.Migration):
    dependencies = [('care', '0008_hospital_location_contact')]
    operations = [migrations.RunPython(add_faq, remove_faq)]
