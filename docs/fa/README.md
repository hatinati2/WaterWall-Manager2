# راهنمای فارسی WaterWall Manager 2

این پوشه محل تمام آموزش‌های فارسی پروژه است. زبان خود نرم‌افزار، پنل، نصب‌کننده، پیام‌ها، خطاها و خروجی‌های Manager 2 انگلیسی خواهد بود؛ فارسی فقط برای مستندات و آموزش‌های این بخش استفاده می‌شود.

## شروع کار

- [نصب پنل Manager 2 و دسترسی با IP:PORT/PATH](manager2-installation.md)
- [نصب و راه‌اندازی WaterWall Core روی Linux VPS](installation.md)
- [فهرست مدل‌ها و وضعیت پشتیبانی آن‌ها](models/README.md)
- [عیب‌یابی و آماده‌سازی گزارش مشکل](troubleshooting.md)

## آموزش مدل‌های تونل

- [انتقال رمزگذاری‌شده سرویس TCP بین دو سرور](models/tcp-encrypted-forwarding.md)

هر مدل جدید باید پیش از معرفی در پنل، آموزش مستقل نصب، پیکربندی، بهره‌برداری، تست، عیب‌یابی و محدودیت‌های امنیتی داشته باشد. راهنما فقط زمانی با وضعیت «آماده» منتشر می‌شود که Recipe متناظر در Manager 2، تست خودکار و بررسی منبع رسمی داشته باشد.

## وضعیت فعلی محصول

شاخه توسعه اکنون پنل انگلیسی، Wizard ساده TCP، API محلی، ورود تک‌مدیر، مسیر خصوصی URL و بخش Logs & Diagnostics دارد. نصب‌کننده Ubuntu نیز در شاخه توسعه اضافه شده است. گزارش تشخیصی قابل کپی یا دانلود است و فقط با اقدام کاربر ارسال می‌شود. ذخیره‌سازی پایدار لاگ، Agent و استقرار خودکار تونل هنوز تکمیل نشده‌اند.

بنابراین دستورهای نصب این پوشه مربوط به **WaterWall Core رسمی** هستند، نه نصب‌کننده Manager 2. راه‌اندازی عملی هر تونل نیز به فایل‌های معتبر دو سمت، نسخه سازگار Core و تنظیمات صحیح شبکه نیاز دارد.

## منابع رسمی

- [مخزن WaterWall Core](https://github.com/radkesvat/WaterWall)
- [صفحه انتشارهای رسمی WaterWall](https://github.com/radkesvat/WaterWall/releases)
- [مستندات رسمی WaterWall](https://radkesvat.github.io/WaterWall-Docs/)
- [مستند رسمی نصب](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/installation)
- [مستند رسمی زنجیره‌ها و تونل TCP دو سروره](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/tutorial-part3)

نسخه منابع رسمی که برای Recipe اولیه بررسی شده‌اند در مستند همان مدل ثبت شده‌اند. برای نسخه‌های بعدی Core باید سازگاری دوباره بررسی شود.
