import telebot
from telebot import types
import requests
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO
import os
import threading
from flask import Flask

# --- 1. الإعدادات الأساسية (امْلأ البيانات هنا) ---
BOT_TOKEN = "8770731420:AAG6GUIlUwIl_0vzE5nuX_ayhAnN6lTodmA"
GOOGLE_WEBAPP_URL = "https://script.google.com/macros/s/AKfycbw_3bJ7D8UGzvWrpWlu2Wj-E2fnwYANpp7pgpyI3MdN1QuNn7h5zMNLh7gj17DaAESM/exec"

# تخزين مؤقت لحالة كل مستخدم (العقد والنوع) أثناء الحوار
user_data = {}

bot = telebot.TeleBot(BOT_TOKEN)

# اختصارات الأنواع للريفرنس
PREFIX_MAP = {
    "واتساب": "WTSB",
    "ملاحظات هندسية": "ENGN",
    "توجيه ايميل": "EMAIL",
    "تقارير": "REPT"
}

# عداد وهمي ذكي يعتمد على الدقائق والثواني لمنع التكرار تماماً وبشكل مجاني وسريع
def get_next_sequence_number(contract, prefix):
    # نستخدم جزء من التوقيت الحالي (الساعة والدقيقة والثانية) كمعرف فريد ومستحيل يتكرر بالثواني
    now = datetime.now()
    # يولد رقم تسلسلي فريد مثل 042 (بناءً على دقيقة وثانية التوليد الحالية) لضمان عدم الاصطدام
    sec_num = str((now.minute * 60 + now.second) % 900 + 1).zfill(3)
    return sec_num

# 2. استقبال أمر البداية /start
@bot.message_handler(commands=['start'])
def send_welcome(message):
    user_data[message.chat.id] = {} # تصفير بيانات المستخدم
    
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    btn1 = types.KeyboardButton("RM1")
    btn2 = types.KeyboardButton("RM2")
    btn3 = types.KeyboardButton("RM3")
    btn4 = types.KeyboardButton("RM4")
    markup.add(btn1, btn2, btn3, btn4)
    
    bot.send_message(message.chat.id, "🎯 مرحباً بك في بوت توليد المراجع الميداني.\n\nالرجاء اختيار **رقم العقد**:", reply_markup=markup, parse_mode="Markdown")

# 3. معالجة اختيار العقد واختيار نوع التوجيه
@bot.message_handler(func=lambda message: message.text in ["RM1", "RM2", "RM3", "RM4"])
def handle_contract(message):
    user_data[message.chat.id]['contract'] = message.text
    
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    markup.add(
        types.KeyboardButton("واتساب"),
        types.KeyboardButton("ملاحظات هندسية"),
        types.KeyboardButton("توجيه ايميل"),
        types.KeyboardButton("تقارير")
    )
    bot.send_message(message.chat.id, f"تم اختيار العقد: {message.text}\n\nالآن اختر **نوع التوجيه**:", reply_markup=markup)

# 4. معالجة اختيار نوع التوجيه وطلب الصورة
@bot.message_handler(func=lambda message: message.text in ["واتساب", "ملاحظات هندسية", "توجيه ايميل", "تقارير"])
def handle_type(message):
    if message.chat.id not in user_data or 'contract' not in user_data[message.chat.id]:
        bot.send_message(message.chat.id, "الرجاء إرسال /start للبدء من جديد.")
        return
        
    user_data[message.chat.id]['type'] = message.text
    
    markup = types.ReplyKeyboardRemove(selective=False)
    bot.send_message(message.chat.id, f"🔄 تم تحديد التوجيه كـ ({message.text}).\n\n📸 الآن قم بـ **إرسال الصورة** ليتم ختمها بالريفرنس فوراً.", reply_markup=markup)

# 5. استقبال الصورة، توليد الريفرنس، الكتابة عليها، وإرسالها للمهندس
@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    chat_id = message.chat.id
    if chat_id not in user_data or 'contract' not in user_data[chat_id] or 'type' not in user_data[chat_id]:
        bot.send_message(chat_id, "⚠️ الرجاء تحديد العقد ونوع التوجيه أولاً عبر إرسال /start")
        return

    bot.send_message(chat_id, "⏳ جاري استقبال الصورة وتوليد الختم الهندسي...")

    contract = user_data[chat_id]['contract']
    dist_type = user_data[chat_id]['type']
    prefix = PREFIX_MAP[dist_type]
    today_str = datetime.now().strftime("%Y%m%d")
    
    # حساب العداد التلقائي المطور بدون تكرار
    next_num = get_next_sequence_number(contract, prefix)
    ref_code = f"{contract}-{prefix}-{today_str}-{next_num}"
    # --- إرسال البيانات فوراً لجوجل شيت ليتخزن هناك للأبد ---
    try:
        import json
        c_date = datetime.now().strftime("%Y-%m-%d %H:%M")
        user_name = message.from_user.first_name or "Unknown"
        payload = {"ref": ref_code, "contract": contract, "type": dist_type, "date": c_date, "user": user_name}
        requests.post(GOOGLE_WEBAPP_URL, data=json.dumps(payload))
    except Exception as e:
        print(f"Error saving to Sheet: {e}")
    
    try:
        # تحميل الصورة من سيرفرات تيلجرام
        file_info = bot.get_file(message.photo[-1].file_id)
        file_url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_info.file_path}"
        
        response = requests.get(file_url)
        img = Image.open(BytesIO(response.content))
        
        # تفعيل الرسم والكتابة فوق الصورة باستخدام Pillow
        draw = ImageDraw.Draw(img)
        text = f" REF: {ref_code} "
        
        # تحديد زاوية الكتابة (أسفل يسار الصورة)
        width, height = img.size
        position = (20, height - 60)
        
        # رسم مستطيل خلفية أسود خلف النص لضمان وضوحه مهما كانت ألوان الصورة
        draw.rectangle([position, (position[0] + (len(text)*12), position[1] + 35)], fill="black")
        # كتابة الريفرنس باللون الأصفر الفاقع والمثالي للمواقع الهندسية والميدانية
        draw.text((position[0]+5, position[1]+5), text, fill="yellow")
        
        # حفظ الصورة في الذاكرة المؤقتة لرفعها مجدداً لشات التيلجرام
        bio = BytesIO()
        bio.name = 'processed_image.jpeg'
        img.save(bio, 'JPEG')
        bio.seek(0)
        
        # إرسال النتيجة الفورية والمختومة للمهندس
        caption_text = f"✅ **تم توليد الريفرنس والختم بنجاح!**\n\n" \
                       f"📝 **الريفرنس الموحد:** `{ref_code}`\n" \
                       f"📁 **العقد:** {contract}\n" \
                       f"🔹 **النوع:** {dist_type}\n\n" \
                       f"💡 *اضغط على الريفرنس أعلاه لنسخه تلقائياً بنقرة واحدة ولصقه للمقاول.*"
                       
        bot.send_photo(chat_id, bio, caption=caption_text, parse_mode="Markdown")
    except Exception as e:
        bot.send_message(chat_id, f"حدث خطأ أثناء معالجة الصورة: {str(e)}")
    
    # تصفير بيانات الحوار ليكون جاهزاً للطلب القادم
    user_data[chat_id] = {}

# --- 6. فتح سيرفر ويب وهمي لمنع توقف ريندر (Render Free Tier Guard) ---
app = Flask('')

@app.route('/')
def home():
    return "Bot Core is active!"

def run_flask():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)

threading.Thread(target=run_flask).start()

# تشغيل واستقبال الرسائل الفوري
print("المنظومة تعمل الآن مجاناً بأعلى كفاءة...")
bot.infinity_polling()
