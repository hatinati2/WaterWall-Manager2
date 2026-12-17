# تونل TCP رمزگذاری‌شده با Multiplexing (Mux)

این مدل، اولین ترکیب چندماژولی در WaterWall Manager 2 است. به‌جای اینکه برای هر اتصال منطقی یک مسیر انتقال مستقل بسازد، چند جریان TCP را با ماژول **Mux** روی تعداد کمتری اتصال والد عبور می‌دهد. لایه‌ی **WaterWall Encryption** نیز داده‌ی انتقالی را رمزگذاری می‌کند.

**توجه:** Mux خودش رمزنگاری نیست و این مدل از TLS استفاده نمی‌کند. رمزنگاری این مدل همان لایه‌ی AEAD رسمی WaterWall است. انتخاب TLS در Manager 2 تا زمان آماده‌شدن مدیریت امن گواهی و کلید خصوصی در پنل فعال نشده است.

## پیش‌نیازها

- هر دو سرور Manager 2 را با نصب یکپارچه و Core رسمی پشتیبانی‌شده نصب کرده باشند.
- نسخه‌ی Core دو سمت باید با Recipe تولیدشده سازگار باشد؛ هر دو نصب معمول Manager 2 از نسخه‌ی Core پین‌شده‌ی یکسان استفاده می‌کنند.
- پورت Listener سمت سرور مقصد از سمت سرور مبدأ قابل دسترسی باشد.
- سرویس مقصد روی سرور B فعال و از همان سرور قابل دسترسی باشد.

## راه‌اندازی در پنل

### روی سرور A — سمت Client

1. وارد پنل Manager 2 سرور A شوید و به بخش **New Tunnel** بروید.
2. نقش محلی را روی **Client** قرار دهید.
3. در گزینه‌ی **Connection handling**، مدل **Multiplex concurrent connections (Mux)** را انتخاب کنید.
4. آدرس سرور B، آدرس Bind و پورت WaterWall Listener روی B، آدرس و پورت سرویس مقصد روی B، و آدرس Bind و پورت ورودی کاربران روی A را وارد کنید.
5. روی **Apply & Start on This Server** بزنید.
6. فایل **Download partner package** را دریافت کنید.

### روی سرور B — سمت Server

1. وارد پنل Manager 2 سرور B شوید.
2. از بخش **Import partner package** همان فایل را انتخاب کنید.
3. Manager 2 زوج پیکربندی را با همان Recipe و نسخه‌ی ماژول‌ها دوباره اعتبارسنجی می‌کند، سمت Server را اعمال می‌کند و Core محلی را شروع می‌کند.

هر دو سرور باید از همین Recipe استفاده کنند. انتخاب مدل متفاوت در دو سمت، زوج سازگار تولید نمی‌کند.

## آدرس‌ها و پورت‌ها

هیچ IP، آدرس Bind یا پورتی در این مدل به یک مقدار ثابت قفل نشده است.

| ورودی | کاربرد |
| --- | --- |
| Client listener bind address | آدرسی که Listener ورودی روی A روی آن گوش می‌دهد |
| Client listener port | پورتی که برنامه‌ها و کاربران به آن روی A متصل می‌شوند |
| Destination server address | آدرس سرور B که Client از A به آن وصل می‌شود |
| Server listener bind address | آدرس Bind مربوط به Listener انتقال روی B |
| WaterWall listener port | پورت انتقال روی B؛ پورت Connector سمت Client نیز همین مقدار است |
| Final service address | آدرس واقعی سرویسی که از B قابل دسترسی است |
| Final service port | پورت سرویس مقصد روی B |

پورت‌های Listener با حساب سیستمی محدودشده‌ی فعلی باید در بازه‌ی 1024 تا 65535 باشند. پورت سرویس مقصد از 1 تا 65535 قابل انتخاب است.

آدرس Bind با آدرس مقصد Connector تفاوت دارد. مقدارهای wildcard مانند `0.0.0.0` و `::` برای Bind یک Listener معتبرند، اما آدرس مقصد اتصال نیستند.

## ماژول‌های استفاده‌شده

Manager 2 زنجیره را از روی ماژول‌های allowlist‌شده می‌سازد:

- **Multiplexing (Mux):** در سمت Client از `MuxClient` و سمت Server از `MuxServer` استفاده می‌شود. تنظیمات flow control در دو سمت هماهنگ ساخته می‌شوند.
- **WaterWall Encryption:** در سمت Client از `EncryptionClient` و سمت Server از `EncryptionServer` استفاده می‌شود. Secret تصادفی ساخته شده و تنظیمات دو سمت یکسان است.
- **TCP Listener / Connector:** برای ورودی کاربران، ارتباط بین دو سرور و اتصال به سرویس نهایی استفاده می‌شود.

ترتیب داخلی Client و Server به‌صورت خودکار و متناظر ساخته می‌شود. نیازی به ساخت Node، ویرایش `next` یا دستکاری JSON نیست.

در نسخه‌ی نخست، تنظیمات Mux با انتخاب محافظه‌کارانه‌ی timer-based و Reactive flow control ساخته می‌شوند. تنظیمات پیشرفته‌ی حافظه، تعداد اتصال‌های والد و flow control تا زمان تست کارایی و مصرف منابع از پنل عادی ارائه نمی‌شوند.

## انتقال Partner package

فایل Partner package هر دو کانفیگ متناظر و Secret مشترک رمزنگاری را در خود دارد. آن را فقط از کانال امن مورداعتماد، مانند SCP/SSH یا شبکه‌ی خصوصی، به سرور B منتقل کنید. فایل را در مخزن عمومی، Issue عمومی یا چت ناامن قرار ندهید.

## شبکه و Firewall

Manager 2 هیچ Rule فایروال، NAT، Route، sysctl یا Interfaceای را خودکار تغییر نمی‌دهد.

- پورت WaterWall Listener روی B را فقط برای آدرس عمومی سرور A مجاز کنید.
- پورت Client Listener روی A را فقط برای شبکه‌ها یا کاربرانی که باید سرویس را استفاده کنند در دسترس قرار دهید.
- از عمومی‌کردن پنل مدیریت خودداری کنید. پنل از HTTP مستقیم IP استفاده می‌کند و HTTP رمز عبور یا Session را در مسیر شبکه رمزگذاری نمی‌کند؛ دسترسی پنل را به IP مدیریتی مورداعتماد یا VPN محدود کنید.

## وضعیت TLS و Half-Duplex

نسخه‌ی فعلی Core شامل Nodeهای TLS و Half-Duplex است، اما این دو قابلیت هنوز در ماژول‌ساز Manager 2 فعال نشده‌اند:

- **TLS:** ابتدا باید دریافت، اعتبارسنجی، نگهداری، بازیابی و انتقال امن Certificate و Private Key در دو پنل پیاده‌سازی شود. Manager 2 برای فعال‌کردن TLS اعتبارسنجی گواهی را خاموش نمی‌کند و مسیر بدون گواهی را به‌عنوان TLS معرفی نمی‌کند.
- **Half-Duplex:** این قابلیت به دو مسیر مستقل Upload و Download و زوج‌سازی صحیح سمت Server نیاز دارد. تا زمان ساخت و تست هر دو مسیر، در فهرست ترکیب‌های قابل اجرا قرار نمی‌گیرد.

این ماژول‌ها در کاتالوگ با وضعیت **INTEGRATION PENDING** نمایش داده می‌شوند؛ وجود Node در Core به‌تنهایی به معنای فعال‌بودن آن در Manager 2 نیست.

## شواهد و محدودیت‌ها

تست خودکار Core برای این Recipe دو پردازش مستقل Core رسمی v1.6.4 را روی loopback اجرا می‌کند و صحت بازگشت payload باینری را بررسی می‌کند. این تست، شواهد اجرای محلی مسیر Mux + Encryption است؛ جای تست دو VPS واقعی، اینترنت عمومی، Firewall شرکت ارائه‌دهنده، کارایی طولانی‌مدت یا فشار همزمان کاربران را نمی‌گیرد.

وضعیت `systemd active` به‌تنهایی موفقیت handshake یا عبور ترافیک برنامه را ثابت نمی‌کند. پس از Import روی B، اتصال واقعی برنامه یا سرویس خودتان را آزمایش کنید.

## منابع رسمی بررسی‌شده

- [سورس رسمی WaterWall Core — نسخه‌ی پین‌شده‌ی v1.6.4](https://github.com/radkesvat/WaterWall/tree/4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4)
- [مستند MuxClient](https://github.com/radkesvat/WaterWall/blob/4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4/tunnels/MuxClient/description.md)
- [مستند MuxServer](https://github.com/radkesvat/WaterWall/blob/4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4/tunnels/MuxServer/description.md)
- [تست رسمی Mux timer roundtrip](https://github.com/radkesvat/WaterWall/tree/4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4/tests/cases/mux_timer_roundtrip)
- [مستند رسمی EncryptionClient](https://github.com/radkesvat/WaterWall/blob/4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4/tunnels/EncryptionClient/description.md)
- [مستند رسمی EncryptionServer](https://github.com/radkesvat/WaterWall/blob/4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4/tunnels/EncryptionServer/description.md)
