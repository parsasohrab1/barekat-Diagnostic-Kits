# پروفایل آداپتر دستگاه — Applied Biosystems QuantStudio 5

وضعیت: پروفایل مرجع توسعه؛ سازگاری عملیاتی هنوز با فایل واقعی دستگاه تأیید نشده است.
نسخه پروفایل: 0.1
تاریخ: ۱۵ دسامبر ۲۰۲۶

## 1. انتخاب دستگاه

دستگاه مبنای توسعه اولیه Parsel، **Applied Biosystems QuantStudio 5، پیکربندی 96-well** از Thermo Fisher Scientific است.

دلیل انتخاب:
- برای این مدل صفحه عرضه/استعلام در بازار تجهیزات آزمایشگاهی ایران پیدا شده است؛ این شاهد عرضه فروشنده است، نه آمار فراوانی نصب یا سهم بازار.
- Thermo Fisher راهنمای فنی رسمی برای سیستم‌های QuantStudio 3 و 5 منتشر کرده که ساختار فایل‌های import/export و ابزار خط فرمان را توضیح می‌دهد.
- نرم‌افزار Design and Analysis برای این خانواده فایل native آزمایش و خروجی‌های قابل‌مصرف در workflowهای نرم‌افزاری ارائه می‌کند.

## 2. مرز پشتیبانی

| مورد | تصمیم پروفایل |
|---|---|
| سازنده | Applied Biosystems / Thermo Fisher Scientific |
| مدل | QuantStudio 5 |
| پیکربندی هدف | 96-well |
| نرم‌افزار | QuantStudio Design and Analysis Desktop Software |
| فایل native | EDS؛ نگهداری برای provenance و بازبینی |
| exportهای هدف برای توسعه | CSV یا TXT از نرم‌افزار؛ RDML فقط در صورت تولید معتبر و نمونه‌برداری‌شده |
| داده موردنیاز برای QPCR-CURVE | مقادیر خام/آمپلیفیکیشن در سطح well و cycle |
| داده summary | Ct/Cq، sample, target, well و flags در صورت export |
| خروجی صرفاً Ct | برای inference منحنی کافی نیست و نباید به‌عنوان raw curve تفسیر شود |

## 3. قرارداد دریافت فایل

### 3.1 اصل provenance
1. فایل native یا فایل exportشده بدون دستکاری حفظ شود.
2. SHA-256 فایل اصلی قبل از parsing محاسبه و ثبت شود.
3. نام فایل، تاریخ export، نسخه نرم‌افزار، مدل دستگاه و شناسه run به‌عنوان metadata ثبت شوند.
4. هر تبدیل CSV/TXT/RDML باید parser version و profile version داشته باشد.
5. هر ستون ناشناخته در raw row حفظ شود؛ حذف بی‌صدا مجاز نیست.

### 3.2 جداسازی فایل‌ها
- .eds: فایل native آزمایش؛ در نسخه فعلی Parsel parser مستقیم EDS ادعا نمی‌شود.
- .csv / .txt: تنها پس از تعیین export configuration و تأیید header واقعی دستگاه parse می‌شوند.
- .rdml: فقط پس از اعتبارسنجی schema و نمونه واقعی؛ پسوند به‌تنهایی اثبات RDML معتبر نیست.
- PDF یا تصویر گزارش دستگاه، ورودی منحنی خام نیست.

### 3.3 حداقل metadata لازم
instrument_vendor, instrument_model, software_name, software_version, run_id, plate_id, well_id, sample_id, target, dye, assay_id, export_format, export_timestamp, source_sha256.

در صورت نبود metadata، مقدار ساختگی تولید نمی‌شود؛ رکورد incomplete علامت‌گذاری یا برای workflow نیازمند آن رد می‌شود.

## 4. نگاشت داده به مدل QPCR-CURVE

مدل پژوهشی فعلی QPCR-CURVE انتظار 40 مقدار چرخه‌ای Cyc1..Cyc40 و metadataهای card, dye, position را دارد. این schema معادل schema خروجی QuantStudio نیست.

بنابراین adapter باید دو لایه داشته باشد:
1. **Vendor parser:** استخراج بدون اتلاف داده‌های cycle/well از export واقعی QuantStudio 5 و نگهداری metadata و raw row.
2. **Model mapper:** تبدیل به schema مدل فقط پس از تعیین سازگاری تعداد چرخه، نوع سیگنال، dye/target، baseline handling و normalization.

اگر تعداد چرخه، تعریف سیگنال یا preprocessing با training manifest مدل هم‌خوان نباشد، inference باید رد شود؛ نباید cycleها را truncate، pad یا به‌صورت حدسی rescale کرد.

به‌ویژه، Ctهای exportشده از نرم‌افزار دستگاه نباید با predicted_ct مدل جایگزین یا مخلوط شوند. هر دو باید با نام و provenance جداگانه نگهداری شوند.

## 5. توسعه مرحله‌ای آداپتر

| مرحله | کار | معیار تکمیل |
|---|---|---|
| A | تعریف profile و metadata | همین سند و profile ID ثبت شود |
| B | دریافت نمونه export واقعی | حداقل یک export با raw/amplification data و یک summary export، با مجوز استفاده |
| C | استخراج schema | header، delimiter، encoding، decimal separator، missing values و cycle columns مستند شوند |
| D | پیاده‌سازی parser اختصاصی | parse deterministic، حفظ raw fields و خطاهای صریح |
| E | تست fixture | golden fixture مستعارسازی‌شده و تست‌های round-trip/schema |
| F | نگاشت به QPCR-CURVE | سازگاری با training schema و manifest اثبات شود |
| G | آزمون دستگاهی | مقایسه با نرم‌افزار QuantStudio و بازبینی مسئول آزمایشگاه |

## 6. تست‌های الزامی
- CSV/TXT با encoding و delimiter معتبر و نامعتبر.
- فایل خالی، header ناقص، ستون cycle تکراری و cycle ناقص.
- missing/Undetermined Ct بدون تبدیل به صفر.
- raw fluorescence در برابر normalized/amplification data با شناسه جدا.
- چند target و چند dye برای یک well.
- عدم اختلاط Ct گزارش‌شده دستگاه با Ct پیش‌بینی‌شده مدل.
- حفظ SHA-256، run/well IDs و raw row.
- رد فایل با تعداد چرخه یا feature schema ناسازگار با manifest مدل.
- عدم پذیرش patient/sample outputs در ماژول HIV-DILUTION.

## 7. شکاف‌های باز
- نمونه واقعی QuantStudio 5 هنوز در اختیار تیم نیست.
- نسخه نرم‌افزار و export configuration تعیین نشده است.
- parser اختصاصی QuantStudio 5 هنوز نوشته و با fixture واقعی تست نشده است.
- سازگاری مدل پژوهشی فعلی با داده QuantStudio 5 اثبات نشده است.
- هیچ آزمایشگاه هدف یا تأیید مسئول فنی وجود ندارد.

تا بسته‌شدن این شکاف‌ها، وضعیت آداپتر **provisional / not validated** است و محصول نباید «سازگار با QuantStudio 5» به‌صورت ادعای عملیاتی/تجاری معرفی شود.

## 8. منابع
1. [Thermo Fisher — QuantStudio Design and Analysis Software Command-Line Application User Guide, MAN0010409](https://documents.thermofisher.com/TFS-Assets/LSG/manuals/MAN0010409_QuantStudio_CLA_UG.pdf)
2. [QuantStudio Design and Analysis Desktop Software User Guide, MAN0010408](https://warwick.ac.uk/fac/sci/lifesci/tic/genomics/rtpcr/man0010408_quantstudiodesign_analysis_desktop_software_ug.pdf)
3. [نمونه فهرست عرضه QuantStudio 5 در بازار ایران — مبناژن](https://www.mabnamed.com/products/1451)

## 9. مشخصات استخراج مستندشده از راهنمای سازنده

بر اساس راهنمای Thermo Fisher با شماره انتشار MAN0010409، نرم‌افزار QuantStudio Design and Analysis می‌تواند از فایل آزمایش `.eds` خروجی متنی tab-delimited و خروجی RDML تولید کند. در خروجی متنی، بخش‌های داده از یکدیگر تفکیک شده‌اند و ستون‌ها ممکن است با تنظیمات export سفارشی یا حذف شوند.

### 9.1 بخش Raw data

- ستون‌های کلیدی: `Well`، `Cycle` و یک یا چند ستون Filter Set.
- هر ردیف، یک well و یک cycle را توصیف می‌کند.
- مقادیر این بخش، قرائت‌های فلورسانس خام و پیش از normalization با passive reference هستند.

### 9.2 بخش Amplification data

- ستون‌های کلیدی: `Well`، `Cycle`، `Target Name` و `Rn`.
- ستون `Delta Rn` در صورت وجود، داده baseline-compensated را ارائه می‌کند.
- این بخش داده پردازش‌شده است و نباید با Raw data ادغام یا جایگزین شود.

### 9.3 وضعیت Parser

ماژول `parsel_diagnostics.importers.quantstudio` اکنون بخش‌های Raw data و Amplification data را جداگانه استخراج می‌کند، metadata هدر را نگه می‌دارد، ستون‌های Well/Cycle و اندازه‌گیری‌ها را اعتبارسنجی می‌کند و ردیف‌های تکراری Well/Cycle را رد می‌کند. مقادیر خالی Delta Rn به‌صورت missing باقی می‌مانند.

تست‌های فعلی بر اساس fixtureهای synthetic ساخته‌شده از مشخصات منتشرشده هستند؛ این تست‌ها **اعتبارسنجی با فایل واقعی دستگاه نیستند**. یک لایه تبدیل اولیه به schema مدل QPCR-CURVE در بخش ۱۰ اضافه شده است؛ این اتصال صرفاً تبدیل داده در سطح کد است و به معنی تأیید سازگاری علمی سیگنال یا فعال بودن inference عملیاتی نیست. نگاشت Filter Set به dye و انتخاب نوع سیگنال سازگار با داده آموزش همچنان به شواهد مستقل نیاز دارد.

منبع: Thermo Fisher Scientific, *QuantStudio Design and Analysis Software — Command-Line Application for QuantStudio 3 and 5*, MAN0010409, Chapter 3, pp. 26–33.


## 10. وضعیت Model Mapper

ماژول `parsel_diagnostics.importers.quantstudio_mapper` اضافه شده است. این لایه فقط زمانی می‌تواند جدول Raw data را به schema چهل‌چرخه‌ای QPCR-CURVE تبدیل کند که تمام شروط زیر صریحاً فراهم باشند:

- هویت دستگاه در metadata برابر QuantStudio 5 باشد.
- Filter Set مورد استفاده و برچسب dye به‌صورت صریح انتخاب شوند؛ نگاشت خودکار Filter Set به dye انجام نمی‌شود.
- نگاشت شماره Well به موقعیت استاندارد مانند A1 توسط caller ارائه شود؛ شماره well بدون plate layout به موقعیت حدس زده نمی‌شود.
- هر Well دقیقاً چرخه‌های 1 تا 40 را داشته باشد؛ هیچ padding، truncation یا resampling انجام نمی‌شود.
- سیگنال انتخاب‌شده با نوع سیگنال مورد انتظار مدل یکسان باشد و این تطابق با تأیید مهندسی و reference قابل ردیابی ثبت شود.
- SHA-256 فایل منبع در Parser از بایت‌های اصلی محاسبه و همراه شناسه run ثبت شود.

خروجی علاوه بر ویژگی‌های `Cyc1..Cyc40`، provenance مربوط به مدل دستگاه، Filter Set، نوع سیگنال، مرجع بازبینی سازگاری و hash محاسبه‌شده فایل را نگه می‌دارد. Mapper مقادیر خام را تغییر مقیاس نمی‌دهد؛ normalization `curve - min(curve) + 1` در مرحله آماده‌سازی ورودی Predictor انجام می‌شود. یک تست synthetic برابری این مسیر با فرمول پیش‌پردازش آموزش را بررسی می‌کند.

**محدودیت مهم:** تست‌های Mapper با داده synthetic هستند. وجود این کد و موفقیت تست‌ها، هم‌ارزی سیگنال QuantStudio با داده آموزشی TAC را ثابت نمی‌کند. تا زمانی که نوع سیگنال دقیق در داده آموزشی و خروجی واقعی دستگاه با سند و مقایسه مستقل تطبیق داده نشوند، اتصال Mapper به inference عملیاتی ممنوع باقی می‌ماند.


### ثبت منشأ فایل

SHA-256 در خود Parser از بایت‌های دقیق فایل ورودی محاسبه می‌شود؛ بنابراین BOM و بایت‌های اصلی نیز در hash لحاظ می‌شوند. Mapper این hash محاسبه‌شده را از شیء Parse دریافت می‌کند و دیگر به hash واردشده توسط caller اعتماد نمی‌کند. این hash شناسه تمامیت فایل است، نه امضای دیجیتال یا اثبات اصالت صادرکننده.
