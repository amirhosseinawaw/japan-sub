# 🇯🇵 Smart Subscription v2 | ساب‌لینک هوشمند ژاپن

اشتراک خودکار سرورهای **ژاپن** (و چند کشور دیگر) برای **v2rayNG**،
برنامه‌های هستهٔ **sing-box** مثل **Karing** و **Clash/Mihomo**.

## ساب‌لینک‌ها

| کاربرد | لینک |
|---|---|
| 🇯🇵 ژاپن (اصلی) | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub.txt` |
| 🌍 همه کشورها | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_all.txt` |
| 🇩🇪 آلمان | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_de.txt` |
| 🇳🇱 هلند | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_nl.txt` |
| 🇸🇬 سنگاپور | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_sg.txt` |
| 🇫🇮 فنلاند | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/sub_fi.txt` |
| Clash / Mihomo | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/clash.yaml` |
| sing-box | `https://raw.githubusercontent.com/amirhosseinawaw/zargari-sub/main/singbox.json` |

- **v2rayNG:** ‏Subscription group settings ← ‏+ ← چسباندن لینک ← Update subscription
- **Karing:** ‏Profiles ← ‏+ ← ‏Add subscription ← چسباندن لینک
- در برنامه، آپدیت خودکار اشتراک را روی ۳۰ دقیقه بگذارید تا همیشه تازه باشد.

اسم هر سرور اطلاعاتش را نشان می‌دهد؛ مثلاً
`🇯🇵 JP-01 | vless | 180ms | 45Mbps | ★★★`
یعنی تأخیر واقعی، سرعت دانلود اندازه‌گیری‌شده و ستارهٔ پایداری
(سروری که در اجراهای قبلی هم سالم بوده).

## نسخهٔ ۲ چه فرقی دارد؟

هر **۳۰ دقیقه** GitHub Actions اسکریپت `update.py` را اجرا می‌کند:

1. از ۹ لیست عمومی کانفیگ، با **رجکس** لینک‌های `vless`، `vmess`،
   `trojan`، `ss`، `hysteria2` و `tuic` استخراج می‌شوند.
2. کشور واقعی **همهٔ** سرورها با دیتابیس آفلاین GeoIP مشخص می‌شود؛
   پس سرور ژاپنیِ بدون برچسب هم پیدا می‌شود (در نسخهٔ ۱ فقط
   سرورهای دارای اسم ژاپن دیده می‌شدند).
3. **تست واقعی اتصال:** با هستهٔ sing-box به هر نامزد واقعاً وصل
   می‌شویم و درخواست HTTPS می‌فرستیم؛ سرور «زنده ولی خراب» حذف
   می‌شود. بهترین‌ها تست سرعت دانلود هم می‌گیرند.
4. **حافظهٔ پایداری** (`history.json`): سروری که چند اجرا پشت سر
   هم سالم بوده، بالاتر می‌آید و ستاره می‌گیرد.
5. خروجی‌ها مرتب و کامیت می‌شوند؛ لینک‌ها ثابت‌اند.

## نکته‌ها

- سرورها **عمومی و رایگان**‌اند و دیگران منتشرشان کرده‌اند؛
  پایداری و سرعت از شبکهٔ شما ممکن است با اندازه‌گیری گیت‌هاب فرق
  کند. برای کار حساس (بانک و …) استفاده نکنید.
- مخزن عمومی است تا برنامه‌ها بدون ورود به حساب ساب‌لینک را
  بخوانند؛ هرکسی لینک را داشته باشد می‌تواند استفاده کند.
- منابع در ابتدای `update.py` (فهرست `SOURCES`) قابل ویرایش‌اند.
