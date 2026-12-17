# راهنمای فارسی WaterWall Manager 2

این پوشه محل تمام آموزش‌های فارسی پروژه است. زبان خود نرم‌افزار، پنل، نصب‌کننده، پیام‌ها، خطاها و خروجی‌های Manager 2 انگلیسی خواهد بود؛ فارسی فقط برای مستندات و آموزش‌های این بخش استفاده می‌شود.

## شروع کار

- [نصب پنل Manager 2 و دسترسی با IP:PORT/PATH](manager2-installation.md)
- [راهنمای نصب دستی Core برای بازیابی یا نصب مستقل (اختیاری)](installation.md)
- [فهرست مدل‌ها و وضعیت پشتیبانی آن‌ها](models/README.md)
- [عیب‌یابی و آماده‌سازی گزارش مشکل](troubleshooting.md)

## آموزش مدل‌های تونل

- [انتقال رمزگذاری‌شده سرویس TCP بین دو سرور](models/tcp-encrypted-forwarding.md)

هر مدل جدید باید پیش از معرفی در پنل، آموزش مستقل نصب، پیکربندی، بهره‌برداری، تست، عیب‌یابی و محدودیت‌های امنیتی داشته باشد. راهنما فقط زمانی با وضعیت «آماده» منتشر می‌شود که Recipe متناظر در Manager 2، تست خودکار و بررسی منبع رسمی داشته باشد.

## وضعیت فعلی محصول

شاخه توسعه اکنون پنل انگلیسی، Wizard ساده TCP، ورود تک‌مدیر، مسیر خصوصی URL و Logs & Diagnostics دارد. نصب‌کننده Ubuntu پنل و Core رسمی v1.6.4 را در یک مرحله نصب و SHA-256 و نسخه باینری را بررسی می‌کند. در پنل می‌توان نقش محلی Client/Server را انتخاب کرد، Recipe را روی همان سرور Apply & Start کرد، Partner package را دانلود کرد و در پنل سرور دوم Import کرد. هر پنل کنترل Start/Stop/Restart سرویس Core محلی خودش را دارد.

در CI، دو پردازش مستقل Core v1.6.4 با زوج Recipe اجرا شده‌اند؛ ترافیک TCP رمزگذاری‌شده از مسیر تونل عبور کرده و payload باینری دقیقاً echo شده است. این آزمون روی loopback یک runner موقت انجام شده و تست دو VPS واقعی یا شبکه عمومی نیست. استقرار خودکار از طریق SSH/Agent، تغییر خودکار Firewall و Route، ذخیره پایدار Diagnostics و تست ارتقا/حذف هنوز ارائه نشده‌اند.

در نصب عادی Manager 2 نیازی به نصب دستی Core یا ویرایش JSON نیست. راهنمای نصب دستی Core در این پوشه فقط برای بازیابی یا نصب مستقل پیشرفته است. Partner package حاوی Secret مشترک است و باید از کانال امن منتقل شود.

## منابع رسمی

- [مخزن WaterWall Core](https://github.com/radkesvat/WaterWall)
- [صفحه انتشارهای رسمی WaterWall](https://github.com/radkesvat/WaterWall/releases)
- [مستندات رسمی WaterWall](https://radkesvat.github.io/WaterWall-Docs/)
- [مستند رسمی نصب](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/installation)
- [مستند رسمی زنجیره‌ها و تونل TCP دو سروره](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/tutorial-part3)

نسخه منابع رسمی که برای Recipe اولیه بررسی شده‌اند در مستند همان مدل ثبت شده‌اند. برای نسخه‌های بعدی Core باید سازگاری دوباره بررسی شود.
