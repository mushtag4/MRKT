# MRKT — Phase 13 Risks & Required Owner Decisions

## 1. المخاطر الرئيسية
| المعرّف | الخطر | الأثر | التخفيف |
|---|---|---|---|
| `R13-01` | تراكم تغييرات غير `committed` في المستودع (`Phases 08–12` ما زالت في working tree) | صعوبة الرجوع أو تتبع تغييرات Phase 13 | طلب موافقة المالك على إنشاء Checkpoint `git commit` قبل بدء تنفيذ Phase 13 |
| `R13-02` | بقاء قاعدة التطوير الأساسية `mrkt` عند `a91c2e4b7d01` بينما `b4d2e8f1c903` مطبقة فقط على `mrkt_mig_test_p12` | فشل تشغيل `/api/v1/fx/*` محليًا ضد `mrkt` | ترقية `mrkt` إلى `b4d2e8f1c903` بموافقة المالك قبل اختبار الواجهة |
| `R13-03` | بناء `Inventory` دون `Execution Coordinator` | قد تتكرر حقول أو يختلف الربط لاحقًا | تجميد العقود المشتركة في `P13-T1` وإضافة `source_ref` اختياري لربط `PurchaseAttempt` لاحقًا في Phase 15 |
| `R13-04` | استمرار حجب `MRKT API` (`DEC-10-01`) | عدم وجود بيانات سوق حية | إبقاء `MRKT API` كـ `Primary Integration` (`BLOCKED`) دون استبداله أو استخدام APIs غير رسمية |
| `R13-05` | خطأ تشغيلي عند الضغط على زر `Kill Switch` | إيقاف غير مقصود للتقييمات | نافذة تأكيد واضحة + حقل سبب إلزامي + `AuditLog` + قصر الصلاحية على `ADMIN` |

## 2. القرارات المحسومة من مالك المشروع (`2026-12-19`)
1. **`DEC-13-01` — `Inventory Ownership = SHARED SYSTEM INVENTORY`:** محسوم ومعتمد.
2. **`DEC-13-02` — `Notification Channels = IN_APP ONLY`:** محسوم ومعتمد.
3. **`DEC-13-03` — `Git Handling = REVIEW ONLY`:** محسوم ومعتمد (لا `commit`/`push`/`reset`/`clean`/`stash`/`checkout`).
4. **`DEC-13-04` — `Development Database = BACKUP REQUIRED BEFORE UPGRADE`:** محسوم ومعتمد (الترقية تتطلب تصريحًا مستقلًا بعد مراجعة جاهزية النسخة الاحتياطية).
5. **`DEC-13-05` — `Phase 13 Scope = APPROVE ALL FOUR WORKSTREAMS`:** محسوم ومعتمد بالتنفيذ المتسلسل ببوابات قبول مستقلة.

## 3. التصاريح المتبقية قبل بدء التنفيذ
- تصريح مستقل بتنفيذ خطة النسخ الاحتياطي واختبار الاستعادة ثم ترقية `mrkt` (`a91c2e4b7d01` → `b4d2e8f1c903`).
- تصريح مستقل ببدء تنفيذ `P13-01` (FX Management UI).
