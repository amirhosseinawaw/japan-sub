<div align="center">

# 🌍 Zargari Smart Subscription

### ساب‌لینک هوشمند زرگری

**اشتراک خودکار سرورهای تست‌شدهٔ ژاپن، کره جنوبی، آلمان، هلند، سنگاپور و فنلاند**
برای v2rayNG، برنامه‌های هستهٔ sing-box مثل Karing و Clash/Mihomo

هر نیم ساعت خودش تازه می‌شود؛ بدون دخالت دست، بدون سرور دستی، بدون لیست مرده.

</div>

---

## 🔗 ساب‌لینک‌ها

| کاربرد | لینک |
|---|---|
| 🇯🇵 **ژاپن** (اصلی) | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub.txt` |
| 🌍 **همهٔ کشورها** | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_all.txt` |
| 🇰🇷 **کره جنوبی** | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_kr.txt` |
| 🇩🇪 آلمان | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_de.txt` |
| 🇳🇱 هلند | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_nl.txt` |
| 🇸🇬 سنگاپور | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_sg.txt` |
| 🇫🇮 فنلاند | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_fi.txt` |
| 🧩 Clash / Mihomo | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/clash.yaml` |
| 📦 sing-box | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/singbox.json` |
| 🛡️ ضد نشت TUN (همه کشورها) | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/singbox_tun.json` |
| 🛡️ ضد نشت TUN کره جنوبی | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/singbox_tun_kr.json` |

### چطور اضافه کنم؟

- **v2rayNG:** ‏Subscription group settings ← ‏+ ← چسباندن لینک ← Update subscription
- **Karing:** ‏Profiles ← ‏+ ← ‏Add subscription ← چسباندن لینک
- **Clash / Mihomo:** لینک `clash.yaml` را به‌عنوان پروفایل/اشتراک اضافه کنید.
- در برنامه، **آپدیت خودکار اشتراک** را روی ۳۰ دقیقه بگذارید تا همیشه تازه‌ترین لیست را داشته باشید.

اسم هر سرور، اطلاعاتش را همان‌جا نشان می‌دهد:

```
🇯🇵 JP-01 | vless | 180ms | 45Mbps | ★★★
```

یعنی کشور، پروتکل، تأخیر واقعی، سرعت دانلود اندازه‌گیری‌شده و ستارهٔ پایداری؛
سروری که در اجراهای قبلی هم سالم بوده، ستاره می‌گیرد و بالاتر می‌آید.

---

## ⚙️ چطور کار می‌کند؟

یک GitHub Actions روی همین مخزن، به‌صورت خودکار اسکریپت `update.py` را اجرا می‌کند:

1. **جمع‌آوری** — از ۱۶ لیست عمومی کانفیگ در گیت‌هاب و پست‌های تازهٔ ۳۱ کانال
   عمومی تلگرام، با رجکس بیش از ۲۰ هزار لینک `vless`، `vmess`، `trojan`،
   `ss`، `hysteria2` و `tuic` استخراج می‌شود.
2. **تشخیص کشور واقعی** — کشور هر سرور با دیتابیس آفلاین GeoIP از روی آی‌پی‌اش
   مشخص می‌شود، نه از روی اسمش؛ پس سرور کره‌ایِ بدون برچسب هم پیدا می‌شود و
   سرورِ اشتباه‌برچسب‌خورده حذف. کشور سرورهای نهایی یک بار دیگر هم با یک
   منبع دوم چک می‌شود و هر سروری که کشورش تأیید نشود، از لیست آن کشور
   بیرون می‌رود. هر کشور ساب‌لینک جدا و مخصوص خودش را دارد.
3. **تست واقعی اتصال** — با هستهٔ sing-box به هر نامزد واقعاً وصل می‌شویم و
   درخواست HTTPS می‌فرستیم. سروری که فقط پورتش باز است ولی کار نمی‌کند، حذف می‌شود.
4. **تست سرعت** — بهترین نامزدها تست سرعت دانلود واقعی می‌گیرند.
5. **حافظهٔ پایداری** — سابقهٔ هر سرور در `history.json` نگه داشته می‌شود؛
   سرورهای ثابت و امتحان‌پس‌داده بالاتر می‌آیند.
6. **انتشار** — خروجی‌ها مرتب و کامیت می‌شوند؛ لینک‌ها ثابت‌اند و برنامهٔ شما
   با هر آپدیت، لیست تازه را می‌گیرد.

## ✨ چرا این ساب؟

- ✅ فقط سرورهایی می‌مانند که **واقعاً وصل شده‌اند**، نه فقط اسمشان در یک لیست بوده
- ✅ مرتب‌شده بر اساس **تأخیر + سرعت + پایداری**؛ بهترین‌ها همیشه بالای لیست‌اند
- ✅ پنج کشور در یک اشتراک، یا هر کشور جدا جدا
- ✅ خروجی آماده برای **v2rayNG، Karing و Clash/Mihomo**
- ✅ کاملاً خودکار و رایگان، روی GitHub Actions

---

## ⚠️ نکته‌ها

- سرورها **عمومی و رایگان**‌اند و دیگران منتشرشان کرده‌اند؛ پایداری و سرعت از
  شبکهٔ شما ممکن است با اندازه‌گیری گیت‌هاب فرق کند. برای کار حساس (بانک و …)
  از آن‌ها استفاده نکنید.
- مخزن عمومی است تا برنامه‌ها بدون ورود به حساب ساب‌لینک را بخوانند؛
  هرکسی لینک را داشته باشد می‌تواند از آن استفاده کند.
- منابع در ابتدای `update.py` (فهرست‌های `SOURCES` و `TELEGRAM_CHANNELS`) قابل ویرایش‌اند.

<div align="center">

<img src="footer.png" alt="ساخته شده توسط امیرحسین زرگری" width="720">

</div>
