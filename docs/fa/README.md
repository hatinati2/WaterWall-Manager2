# راهنمای فارسی WaterWall Manager 2

این پوشه محل تمام آموزش‌های فارسی پروژه است. زبان خود نرم‌افزار، پنل، نصب‌کننده، پیام‌ها، خطاها و خروجی‌های Manager 2 انگلیسی خواهد بود؛ فارسی فقط برای مستندات و آموزش‌های این بخش استفاده می‌شود.

## شروع کار

- [نصب پنل Manager 2 و دسترسی با IP:PORT/PATH](manager2-installation.md)
- [راهنمای نصب دستی Core برای بازیابی یا نصب مستقل (اختیاری)](installation.md)
- [فهرست مدل‌ها و وضعیت پشتیبانی آن‌ها](models/README.md)
- [عیب‌یابی و آماده‌سازی گزارش مشکل](troubleshooting.md)
- [آزمون پذیرش دو سرور مستقل و بررسی عبور payload](two-host-acceptance.md)
- [راهنمای اتصال امن دو سرور (Server Pairing)](pairing-foundation.md)

## آموزش مدل‌های تونل

- [انتقال رمزگذاری‌شده سرویس TCP بین دو سرور](models/tcp-encrypted-forwarding.md)
- [انتقال TCP رمزگذاری‌شده با Multiplexing (Mux)](models/tcp-mux-encrypted-forwarding.md)
- [انتقال رمزگذاری‌شدهٔ سرویس UDP بین دو سرور](models/udp-encrypted-forwarding.md)

هر مدل جدید باید پیش از معرفی در پنل، آموزش مستقل نصب، پیکربندی، بهره‌برداری، تست، عیب‌یابی و محدودیت‌های امنیتی داشته باشد. راهنما فقط زمانی با وضعیت «آماده» منتشر می‌شود که Recipe متناظر در Manager 2، تست خودکار و بررسی منبع رسمی داشته باشد.

## وضعیت فعلی محصول

وضعیت زیر پس از Merge مدل UDP در شاخهٔ اصلی `main` برقرار خواهد بود:

- موتور Recipe ماژولار و allowlist‌شده در شاخهٔ اصلی سه Recipe اجرایی دارد: **Encrypted TCP forwarding**، **Mux + Encryption** و **Encrypted UDP forwarding**. هر سه سمت Client و Server را از یک تعریف نسخه‌دار و سازگار تولید می‌کنند. Recipe UDP از UdpListener/UdpConnector و رمزنگاری Datagram استفاده می‌کند و رفتار best-effort UDP را تغییر نمی‌دهد.
- در کاتالوگ ماژول‌ها، **WaterWall Encryption** و **Multiplexing (Mux)** آماده‌اند. **TLS** و **Half-Duplex** فقط قابلیت‌های موجود در Core هستند و یکپارچه‌سازی آن‌ها در Manager 2 هنوز کامل نشده است؛ بنابراین گزینهٔ اجرایی نیستند.
- کارت **Current tunnel** تنظیمات تونل محلی را نمایش می‌دهد و امکان بازکردن همان مقادیر در Wizard، ویرایش و حذف امن سمت محلی را فراهم می‌کند. هر نصب Manager 2 همچنان فقط یک پیکربندی تونل محلی را هم‌زمان مدیریت می‌کند.
- بخش **Server Pairing** با دعوت یک‌بارمصرف، تأیید مستقل اثرانگشت و تبادل هویت رمزنگاری‌شده روی WebSocket موجود کار می‌کند. **Forget on this server** فقط رکورد هویت Peer را از همان نصب حذف می‌کند؛ برای حذف هر دو رکورد باید عملیات در هر دو پنل انجام شود. Pairing به‌تنهایی تونل Core را پیکربندی یا Deploy نمی‌کند.
- CI مسیر Core مدل‌های TCP/Mux و UDP را در یک Runner موقت و با loopback آزمایش می‌کند؛ تست UDP عبور دقیق Datagramهای خالی و باینری را هم بررسی می‌کند. CI مربوط به دو پنل مستقل نیز Pairing/Forget و جریان TCP را پوشش می‌دهد. این شواهد جای آزمون روی دو VPS مستقل و شبکهٔ واقعی را نمی‌گیرند. چنین آزمونی هنوز انجام نشده است.
- انتقال Partner package بین دو سرور همچنان دستی است؛ SSH Agent یا Deploy خودکار راه دور ارائه نشده است. Manager 2 فایروال، Route، sysctl یا رابط شبکه را خودکار تغییر نمی‌دهد.

در نصب عادی Manager 2 نیازی به نصب دستی Core یا ویرایش JSON نیست. راهنمای نصب دستی Core در این پوشه فقط برای بازیابی یا نصب مستقل پیشرفته است. Partner package حاوی Secret مشترک است و باید از کانال امن منتقل شود.
## منابع رسمی

- [مخزن WaterWall Core](https://github.com/radkesvat/WaterWall)
- [صفحه انتشارهای رسمی WaterWall](https://github.com/radkesvat/WaterWall/releases)
- [مستندات رسمی WaterWall](https://radkesvat.github.io/WaterWall-Docs/)
- [مستند رسمی نصب](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/installation)
- [مستند رسمی زنجیره‌ها و تونل TCP دو سروره](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/tutorial-part3)

نسخه منابع رسمی که برای Recipe اولیه بررسی شده‌اند در مستند همان مدل ثبت شده‌اند. برای نسخه‌های بعدی Core باید سازگاری دوباره بررسی شود.
