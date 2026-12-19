# معماری دوماژوله و ماتریس اعتبارسنجی — Parsel Diagnostic Kits

وضعیت: مبنای معماری؛ سرویس‌ها و endpointهای inference مجزا ایجاد شده‌اند، اما جداسازی کامل registry، قراردادهای typed، اتصال end-to-end و آزمون محیط هدف هنوز باز است
نسخه: 0.1
تاریخ: ۱۴ دسامبر ۲۰۲۶

## 1. تصمیم محصول

Parsel دو ماژول مستقل دارد. استقلال صرفاً در سطح نام یا صفحه رابط کاربری نیست؛ داده، مدل، preprocessing، نسخه‌بندی، معیار پذیرش، گزارش، چرخه اعتبارسنجی و مجوز استفاده باید از یکدیگر جدا باشند.

1. **QPCR-CURVE** — تحلیل منحنی qPCR
2. **HIV-DILUTION** — تحلیل استانداردهای رقت HIV

هیچ نتیجه، آستانه، مدل یا معیار عملکردی از یک ماژول نباید به ماژول دیگر منتقل شود.

## 2. مرز عملکرد هر ماژول

### 2.1 QPCR-CURVE
- ورودی پژوهشی: منحنی‌های چرخه‌ای qPCR و metadata لازم برای ردیابی run/plate/well، assay، دستگاه و lot.
- پردازش: اعتبارسنجی ساختار و کفایت منحنی؛ رد داده ناقص/نامعتبر؛ preprocessing نسخه‌دار.
- خروجی پذیرفته‌شده فعلی: وضعیت کیفیت/کفایت داده و طبقه‌بندی پژوهشی الگوی amplification در دامنه داده توسعه؛ Ct فقط اکتشافی است و با ct_use_permitted=false از خروجی پذیرفته‌شده/عملیاتی خارج شده است.
- شواهد فعلی: dataset پژوهشی qPCR-amp-call و holdout گروه‌بندی‌شده بر اساس کارت.
- محدودیت: labelهای amplification معادل تشخیص بیماری نیستند؛ threshold پژوهشی cutoff بالینی نیست.
- وضعیت Ct: تخمین Ct صرفاً exploratory است؛ API مقدار ct_use_permitted=false برمی‌گرداند. در benchmark عمومی QS7 Pro، MAE حدود ۲٫۲۵ چرخه بود و فقط ۵٫۵۶٪ پیش‌بینی‌ها در ±۲ چرخه قرار گرفتند؛ بنابراین این خروجی برای استفاده عملیاتی یا گزارش آزمایشگاهی مجاز نیست.

### 2.2 HIV-DILUTION
- ورودی پژوهشی: داده استانداردهای رقت type=std با ویژگی‌های تعریف‌شده در گزارش مدل.
- پردازش: اعتبارسنجی schema، کنترل نوع رکورد، preprocessing نسخه‌دار و پیش‌بینی فقط برای ردیف استاندارد واجد شرایط.
- خروجی مجاز فعلی: تخمین پژوهشی log10(conc_given) برای استانداردهای رقت در دامنه داده توسعه.
- شواهد فعلی: 480 استاندارد در 122 run؛ split گروهی run-level با 382 train و 98 holdout.
- محدودیت: مدل بار ویروسی بیمار نیست؛ ردیف‌های ukn و ntc در آموزش وارد نشده‌اند؛ نباید خروجی بیمار یا نتیجه تشخیصی تولید کند.

## 3. الزامات جداسازی فنی

| سطح | الزام |
|---|---|
| API | endpointهای inference مجزای /research-models/qpcr-curve و /research-models/hiv-dilution ایجاد شده‌اند؛ ورودی فعلی CSV و validatorهای اختصاصی predictor است. Pydantic response schema محدود و module-typed اضافه شده و preprocessing_version را برمی‌گرداند؛ قرارداد typed برای ردیف‌های ورودی و اتصال end-to-end به workflow import هنوز باز است. |
| ورودی | schema و validator جدا؛ داده HIV استاندارد نباید به parser منحنی qPCR وارد شود و بالعکس. |
| preprocessing | نسخه و checksum مستقل برای هر ماژول؛ تغییر preprocessing نیازمند نسخه جدید است. |
| مدل | artifact، checksum، metadata، feature list و dataset manifest مجزا. |
| registry | namespace و lifecycle مستقل؛ مدل یک ماژول امکان promotion یا validation در ماژول دیگر را نداشته باشد. |
| validation | protocol ID، holdout manifest، reference method و acceptance criteria مستقل. |
| خروجی | نام ماژول، intended use، model version، preprocessing version، status و محدودیت استفاده در هر نتیجه ثبت شود. |
| audit | eventهای مجزا برای هر ماژول، فیلدهای module_id، source hash، model hash و preprocessing_version ثبت می‌شوند؛ ردیابی end-to-end از import تا artifact/storage هنوز نیازمند تکمیل است. |
| گزارش | دو template مستقل با عنوان، واحدها، معیارها و هشدارهای مربوط به همان ماژول. |
| امنیت | tenant/role controls و access log برای هر دو؛ داده خام حداقلی و مستعارشده. |

این جدول، معیار معماری هدف است؛ وجود کامل همه این کنترل‌ها در نسخه فعلی کد ادعا نمی‌شود.

## 4. قراردادهای داده و جلوگیری از اختلاط

### QPCR-CURVE contract
حداقل metadata لازم برای ارزیابی مرتبط:
- study_id مستعار؛ source_file_sha256؛
- instrument_vendor، instrument_model و software_version؛
- assay_or_kit، kit_version و lot؛
- run_id، plate_id، well_id و target؛
- cycle_values با طول/دامنه معتبر؛
- import_format و parser_version؛
- model_version، preprocessing_version و output_status.

اگر metadata لازم برای ردیابی/تفسیر در محیط هدف موجود نباشد، رکورد باید با علت مشخص incomplete/invalid شود؛ نباید مقدار ساختگی جایگزین شود.

### HIV-DILUTION contract
حداقل metadata لازم برای ارزیابی مرتبط:
- study_id مستعار؛ source_file_sha256؛
- run_id و standard_id؛
- رکورد با نوع استاندارد رقت (std) و مقدار مرجع معلوم؛
- ویژگی‌های ورودی دقیق مطابق manifest مدل؛
- assay/kit، lot، instrument و software version در صورت موجود بودن؛
- preprocessing_version و model_version؛
- predicted_log10_value، reference_log10_value و residual.

ورودی ukn، ntc یا نمونه بیمار نباید به‌عنوان استاندارد رقت تفسیر شود. نبودن مقدار مرجع یا metadata ضروری باید به وضعیت غیرقابل ارزیابی منجر شود، نه تولید خروجی ظاهراً معتبر.

## 5. ماتریس شواهد و اعتبارسنجی

| موضوع | QPCR-CURVE | HIV-DILUTION |
|---|---|---|
| هدف ارزیابی | طبقه‌بندی amplification؛ Ct اکتشافی و خارج از endpoint پذیرش | رگرسیون استانداردهای رقت |
| واحد جداسازی train/test فعلی | کارت | run |
| داده موجود | qPCR-amp-call | Harvard Dataverse DOI 10.7910/DVN/0QQNPF |
| holdout مستقل از گروه | بله، در منبع پژوهشی موجود | بله، در منبع پژوهشی موجود |
| اعتبارسنجی خارجی مستقل | اثبات نشده | اثبات نشده |
| روش مرجع محیط هدف | باید توسط آزمایشگاه تعیین شود | مقدار/روش مرجع استاندارد باید توسط آزمایشگاه تعیین شود |
| معیارهای اصلی | Sensitivity/Specificity در سطح label پژوهشی، PR/ROC-AUC و invalid rate؛ Ct فقط در صورت endpoint جداگانه مصوب | Bias، MAE/RMSE در log10، توافق با مقدار مرجع، invalid rate |
| ارزیابی بین دستگاه/lot/site | انجام نشده | انجام نشده |
| کاربرد بیمار | ممنوع/تأییدنشده | خارج از کاربرد |
| گیت TRL5 | اجرای یکپارچه در محیط مرتبط و بازبینی مستقل | اجرای یکپارچه در محیط مرتبط و بازبینی مستقل |

برای هر ماژول پروتکل جداگانه یا دو ضمیمه مستقل با نسخه‌بندی جدا لازم است. حجم نمونه و معیار پذیرش تا تعیین محیط، دامنه و روش مرجع توسط آمارگر/مسئول آزمایشگاه تعیین نمی‌شود و نباید حدس زده شود.

## 6. چرخه عمر مستقل مدل
1. ثبت مدل در حالت staging با dataset manifest، source hashes، preprocessing و checksum فایل.
2. بررسی schema و reproducibility و اجرای تست‌های نرم‌افزاری.
3. قفل مدل، preprocessing، threshold و کد تحلیل پیش از بازکردن holdout مستقل.
4. اجرای پروتکل اعتبارسنجی مستقل با ثبت reference data، exclusions و audit trail.
5. بازبینی نتایج و تصمیم توسط مسئول مستقل واجد صلاحیت.
6. فقط پس از تأیید رسمی و عبور از کنترل‌های نرم‌افزاری/تغییرات، امکان وضعیت validated بررسی شود.
7. promotion به production باید با مجوز، change request و نسخه‌بندی مستقل انجام شود.

**ممنوع:** تغییر status به validated صرفاً با ثبت protocol_id؛ عبور از یک تست واحد؛ مقایسه با داده train؛ یا ثبت دستی metrics بدون شواهد قابل ردیابی.

## 7. شکاف‌های پیاده‌سازی که باید در کد بسته شوند
- [ ] بررسی و جداسازی registry فعلی مشترک به namespaceهای مستقل ماژول‌ها.
- [x] رجیستری اکنون promotion را برای مدل staging یا مدل فاقد protocol ID ثبت‌شده رد می‌کند؛ protocol ID باید با شناسه متصل به نسخه مدل تطابق داشته باشد. مسیر force نیز change request ID می‌خواهد و endpoint مستقیم آن را به workflow کنترل تغییر ارجاع می‌دهد. اعتبار امضا همچنان باید در لایه change-control/validation تأیید شود.
- [x] مسیرهای /ml/evaluate و /ml/evaluate-pilot در production مسدود شدند؛ در محیط غیرproduction ارزیابی grouped out-of-fold ارائه می‌کنند و به‌عنوان اعتبارسنجی مستقل محیط هدف یا مجوز sign-off محسوب نمی‌شوند.
- [x] مسیر data_path در endpointهای ML به دایرکتوری application data محدود شد و مسیرهای خارج از آن رد می‌شوند؛ استفاده از dataset ID ثبت‌شده به‌جای filesystem path همچنان به‌عنوان بهبود بعدی باقی است.
- [~] endpoint پژوهشی مستقل HIV-DILUTION و response schema محدود اضافه شد؛ predictor فقط type=std را می‌پذیرد و ukn/ntc/نمونه بیمار را رد می‌کند. typed schema برای ردیف‌های ورودی و deployment config مستقل هنوز باز است.
- [x] سرویس و endpoint مستقل HIV-DILUTION اضافه شد: فقط type=std را می‌پذیرد، مدل و preprocessing_version را از manifest pin می‌کند، feature count را کنترل می‌کند و خروجی را با برچسب research-only برمی‌گرداند. endpoint با مجوز ML_MANAGE محافظت می‌شود و در production دروازه دسترسی admin-only دارد؛ deployment config مستقل هنوز باز است.
- [~] endpoint پژوهشی مستقل QPCR-CURVE و response schema محدود اضافه شد و از manifest/model جداگانه استفاده می‌کند؛ typed schema برای ردیف‌های ورودی و اتصال end-to-end آن به workflow import هنوز باز است.
- [x] سرویس inference مستقل QPCR-CURVE اضافه شد: دو artifact جداگانه classifier و Ct regressor با SHA-256 pin می‌شوند؛ اسکریپت آموزش manifest شامل hash هر دو artifact تولید می‌کند؛ loader از manifest استفاده می‌کند؛ ورودی 40 چرخه‌ای و metadata لازم اعتبارسنجی می‌شود؛ خروجی صرفاً amplification probability/flag و Ct پژوهشی است، نه تشخیص بیماری.
- [x] تست منفی cross-module در هر دو جهت اضافه شد: HIV-DILUTION ردیف‌های منحنی qPCR و QPCR-CURVE ردیف‌های استاندارد HIV را رد می‌کنند.
- [x] مسیر آموزش classifier اکنون artifact را روی partition آموزش می‌دهد و همان artifact را فقط روی partition نگه‌داشته‌شده ارزیابی می‌کند؛ مبنای خروجی به‌صراحت holdout ثبت می‌شود. endpointهای ارزیابی عمومی نیز از grouped out-of-fold استفاده می‌کنند و در production غیرفعال‌اند.
- [x] تست‌های loader/predictor برای manifest، checksum artifact، preprocessing_version و ناسازگاری featureها در سطح هر ماژول اضافه شده‌اند؛ تست‌های منفی cross-module نیز در هر دو جهت وجود دارند.
- [x] module_id، source hash، model hash و preprocessing_version در audit detail ثبت می‌شوند و تست واحد برای module_id وجود دارد؛ end-to-end audit trace از import تا artifact/storage هنوز باز است.
- [ ] افزودن integration tests با object storage و database واقعی در staging.

## 8. تصمیم فعلی
- هر دو ماژول در نقشه محصول حفظ می‌شوند.
- هیچ ادعای تشخیص بیماری یا viral load بیمار از این دو مدل ساخته نمی‌شود.
- مدل‌های پژوهشی فعلی تا زمان تکمیل گیت‌ها production clinical model نیستند.
- validation service موجود که مسیر resubstitution را مسدود می‌کند باید fail-closed باقی بماند.
- TRL کل محصول تا ارائه شواهد اجرای یکپارچه در محیط مرتبط و بازبینی مستقل، TRL 4 ثبت می‌شود.

## 9. تأییدها
- مالک محصول: در انتظار
- مسئول فنی آزمایشگاه qPCR: در انتظار
- مسئول فنی/آمارگر ماژول HIV standards: در انتظار
- بازبین مستقل اعتبارسنجی: در انتظار
- تاریخ تصویب معماری: تعیین نشده
