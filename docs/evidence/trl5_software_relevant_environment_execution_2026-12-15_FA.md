# گزارش اجرای شواهد نرم‌افزاری مرتبط با TRL 5 — Parsel Diagnostic Kits

**تاریخ اجرا:** ۱۵ دسامبر ۲۰۲۶
**شاخه:** development
**نسخه کد آزموده‌شده:** 7c0bdf46721dc373f854fb98d5fb96f3b1094682
**CI status:** [Run #143](https://github.com/Parsel-Official/Parsel-Diagnostic-Kits/actions/runs/49492770824) — Lint and archive audit passed; unit tests were still running at report time.

## ۱. نتیجه اجرایی

در این مرحله، مسیرهای نرم‌افزاری دو ماژول QPCR-CURVE و HIV-DILUTION با داده‌های پژوهشی عمومی تا سطح API، بررسی checksum مدل، تولید خروجی و ثبت رویداد audit در پایگاه داده آزمایشی اجرا شدند.

**این گزارش ادعای TRL 5 برای کل محصول نیست.** شواهد نرم‌افزاری و یکپارچه‌سازی کنترل‌شده تکمیل شده‌اند، اما اجرای واقعی در محیط مرتبط آزمایشگاهی، تطبیق دستگاه، روش مرجع مستقل و تأیید مسئول آزمایشگاه هنوز انجام نشده است. وضعیت رسمی محصول در این تاریخ **TRL 4** باقی می‌ماند.

## ۲. شواهد آزمون نرم‌افزار

| آزمون | نتیجه |
|---|---|
| کل مجموعه تست محلی، Python 3.11 | 149 passed، 2 skipped |
| Ruff هم‌نسخه با CI (0.8.2) روی src tests scripts | موفق |
| CI run #143 (documentation commit fa0af36) | Lint and public archive audit passed; unit tests were still running at report time |
| docker compose config --quiet | موفق |
| اجرای واقعی Docker Compose | اجرا نشد؛ Docker Engine در دستگاه در دسترس نبود |

دو تست skip شده در خروجی pytest به‌عنوان skipped گزارش شدند؛ آن‌ها را موفقیت اجرایی محسوب نکرده‌ایم.

## ۳. ماژول QPCR-CURVE

### ۳.۱ بازاجرای مدل روی داده عمومی

- فایل: data/real/qpcr_amp_call/niger_final.csv
- SHA-256 ورودی: fb89a8b178c3b4ef24e94145ee4368e6acf615474053169447701ca60483a7e6
- کل ردیف‌ها: 108,680
- ردیف‌های دارای برچسب: 108,675
- ردیف‌های بدون برچسب: 5
- تعداد ویژگی‌های چرخه‌ای: 40
- SHA-256 طبقه‌بند: b05c13be5f9307f2cd451cc4cbb3892d5916b6ce82c01ced93f984f7b31db09c
- SHA-256 رگرسور Ct: 32058125c7ee948f37222d2983f2edadfd74fd37cdbe7e05db0b0043ae49b946
- آستانه استفاده‌شده: 0.50

### ۳.۲ نتایج طبقه‌بندی روی 108,675 ردیف برچسب‌دار

| شاخص | نتیجه |
|---|---:|
| Accuracy | 99.523% |
| Balanced accuracy | 99.369% |
| Sensitivity | 99.010% |
| Specificity | 99.727% |
| Precision | 99.312% |
| F1 | 99.161% |
| ROC-AUC | 0.999828 |
| PR-AUC | 0.999516 |
| TN / FP / FN / TP | 77,562 / 212 / 306 / 30,595 |

### ۳.۳ برآورد Ct

این محاسبه فقط روی 30,595 ردیف truth-positive که مدل آن‌ها را نیز amplified پیش‌بینی کرده و Ct مرجع داشته‌اند انجام شد:

- پوشش نسبت به truth-positiveهای دارای Ct: 99.010%
- MAE: 0.7704 چرخه
- RMSE: 1.0681 چرخه
- R²: 0.9611

این معیار Ct مشروط به شناسایی مثبت مدل است؛ بنابراین نباید با ارزیابی رگرسیون روی تمام truth-positiveها بدون این شرط یکی دانسته شود.

### ۳.۴ بازتولیدپذیری و API

- بازاجرای 500 ردیف اول، خروجی بایت‌به‌بایت یکسان تولید کرد.
- SHA-256 خروجی کامل 108,680 ردیفی: 7ede3c071306469daa383e2a4d95a07c66eef3ed3c3226dd6482c8fb0167de39
- آزمون HTTP روی 600 منحنی عمومی: 200 OK
- منحنی ناقص دارای مقدار غیرمتناهی: 422 Unprocessable Entity
- پاسخ API صریحاً research_only=true و diagnostic_use_permitted=false برگرداند.
- رویداد research.qpcr_curve_inferred ثبت شد و زنجیره hash در پایگاه داده آزمایشی معتبر بود.
- SHA-256 فایل ورودی API: 68e0df9079d4f14370e65194fc7003504c7ba2f4b9ba469139e768cf369bceed

**محدودیت داده:** استقلال آزمایشگاهی/اجرایی فایل ثانویه niger_final.csv و شناسه‌های run/card/instrument آن اثبات نشده است؛ این نتیجه benchmark ثانویه است، نه اعتبارسنجی مستقل آزمایشگاهی. همچنین هم‌ارزی سیگنال TAC با Raw Data یا Rn/Delta Rn دستگاه QuantStudio 5 اثبات نشده است.

## ۴. ماژول HIV-DILUTION

مدل پژوهشی استانداردهای رقت از آرشیو عمومی Harvard Dataverse دوباره آموزش داده شد:

- منبع: data/real/dataverse_files.zip
- SHA-256 آرشیو: 75ceeb0c9eee552f2e823a75a2644d22ee7fdd8de6b83e383875594f0e2c4b27
- ردیف‌های استاندارد رقت: 480
- runهای مستقل: 122
- آموزش: 382 ردیف از 97 run
- آزمون نگه‌داشته‌شده: 98 ردیف از 25 run
- هم‌پوشانی run: صفر
- SHA-256 مدل بازآموزی‌شده: 54d577c2f220f60a3516d91a7387e17da6e3aedac0281e511350e0a3a677b1b4

| شاخص | نتیجه |
|---|---:|
| MAE در مقیاس log10 | 0.002482 |
| RMSE در مقیاس log10 | 0.008093 |
| R² در مقیاس log10 | 0.999947 |
| پوشش پیش‌بینی holdout | 100% |

### آزمون API

- 25 ردیف type=std: 200 OK
- ردیف type=ukn: 422 Unprocessable Entity
- پاسخ API صریحاً research_only=true و diagnostic_use_permitted=false برگرداند.
- رویداد research.hiv_standard_inferred ثبت شد و زنجیره hash در پایگاه داده آزمایشی معتبر بود.
- SHA-256 ورودی API: 8a5fc30d8827ae6019223c0891147215609c8585863eb789be48b843e5fe1c8b

این مدل فقط استانداردهای رقت را تحلیل می‌کند و مدل پیش‌بینی بار ویروسی بیمار نیست. اعتبارسنجی مستقل EQA، بین‌آزمایشگاهی و بین‌دستگاهی انجام نشده است.

## ۵. کنترل‌های ردیابی و مرزبندی

در آزمون‌های API:
- فایل ورودی با SHA-256 شناسایی شد.
- manifest مدل و checksum هر artifact پیش از inference بررسی شد.
- خروجی هر دو endpoint پژوهشی باقی ماند.
- داده ناقص در QPCR-CURVE و ردیف غیر استاندارد در HIV-DILUTION رد شد.
- رویداد inference در audit trail ثبت شد و صحت زنجیره hash بررسی شد.

برای آزمون، manifestها و کپی موقت مدل‌ها در data/models ساخته و پس از آزمون حذف شدند. فایل‌های مدل همچنان در پوشه محلی و git-ignored artifacts/ قرار دارند؛ بنابراین این اجرا به معنی آماده بودن deployment یا فعال بودن inference عملیاتی روی سرور نیست. رجیستری تولید تغییر نکرده و هیچ مدلی promote نشده است.

پایگاه داده آزمون SQLite بود. اتصال واقعی PostgreSQL، Redis، MinIO، سیاست‌های retention/object-lock، backup/restore، رمزنگاری محیط استقرار و آزمون بار روی stack هدف هنوز اجرا نشده‌اند؛ Docker Engine روی دستگاه در دسترس نبود.

## ۶. الزامات باقی‌مانده و مانع ارتقای رسمی

| الزام | وضعیت |
|---|---|
| تعریف دامنه پژوهشی دو ماژول و جداسازی کاربردها | پیش‌نویس موجود؛ تأیید نهایی مالک محصول و آزمایشگاه باقی است |
| آزمون نرم‌افزار و CI | انجام شد |
| اجرای end-to-end API با داده عمومی | انجام شد، در محیط کنترل‌شده و با SQLite |
| کنترل checksum، رد داده نامعتبر و audit trail | در آزمون API تأیید شد |
| فایل واقعی export دستگاه هدف و تطبیق معنای سیگنال | باز |
| روش مرجع مستقل و adjudication نتایج ناسازگار | باز |
| اجرای مطالعه در آزمایشگاه مرتبط با دستگاه/assay/lot مشخص | باز؛ آزمایشگاه همکار تعیین نشده است |
| اجرای stack استقرار هدف و آزمون عملیاتی | باز |
| بازبینی و امضای مستقل پروتکل و نتایج | باز |

## ۷. تصمیم TRL

این اجرا بخش مهمی از شواهد نرم‌افزاری را تکمیل می‌کند و نشان می‌دهد هر دو مسیر پژوهشی از API تا مدل و audit trail در محیط آزمون کنترل‌شده کار می‌کنند. با این حال، آزمون روی داده عمومی و SQLite جایگزین اعتبارسنجی در محیط مرتبط آزمایشگاهی نیست.

**TRL رسمی کل محصول: 4 — بدون تغییر.**
برای ادعای TRL 5، اجرای end-to-end در محیط مرتبط با ورودی/خروجی واقعی یا شبیه‌سازی معتبر محیط هدف، روش مرجع مستقل، معیارهای ازپیش‌تعیین‌شده و بازبینی مستقل لازم است. تا آن زمان هر دو ماژول Research Use Only باقی می‌مانند و هیچ ادعای تشخیصی یا بالینی مجاز نیست.

---

### منابع اجرایی

- کد آزموده‌شده: [commit 7c0bdf4](https://github.com/Parsel-Official/Parsel-Diagnostic-Kits/commit/7c0bdf46721dc373f854fb98d5fb96f3b1094682)
- CI: [Run #143](https://github.com/Parsel-Official/Parsel-Diagnostic-Kits/actions/runs/49492770824) — Lint and archive audit passed; unit tests were still running at report time.
- Intended Use و مرزبندی محصول: docs/product/INTENDED_USE_AND_PRODUCT_BOUNDARY_FA.md
- پروتکل ورود داده واقعی: docs/REAL_DATA_INGESTION.md
- ارزیابی معنای سیگنال و QuantStudio 5: docs/evidence/qpcr_signal_semantics_compatibility_assessment.md
