# Платформи для приватного продавця авто в Чикаго (IL)

Дата дослідження: 2026-11-28. Позначка "(перевірити)" означає, що факт підтверджено лише вторинними джерелами, застарілими даними або взагалі не знайдено. Ціни змінюються, тож перед оплатою звіряйте їх у застосунку чи на сайті платформи.

## 0. Юридичний ризик, який треба знати першим

Ви продаєте як приватна особа без дилерської ліцензії. У Іллінойсі ліцензія Secretary of State потрібна тим, хто продає 5 і більше вживаних авто на рік: [625 ILCS 5/5-102](https://ilga.gov/legislation/ilcs/documents/062500050K5-102.htm). Точний поточний текст і штрафи перевірте на ilga.gov (перевірити). Платформи цього порогу не контролюють, але масове постування кількох авто одночасно виглядає як "curbstoning" ([опис](https://www.nerdwallet.com/article/loans/auto-loans/facebook-marketplace-buy-sell-car)). Якщо оборот наближається до 5 авто на рік, потрібна ліцензія. Інакше ризик не в бані акаунта, а в штрафі від штату.

## 1. Огляд платформ

Скорочення: ПП = чи може приватний продавець розмістити авто.

### Facebook Marketplace
- **ПП:** так, безкоштовно ([Autotrader](https://www.autotrader.com/car-shopping/facebook-marketplace-vehicles)). Dealer-акаунти не можуть публікувати авто в Marketplace з початку 2023: Meta припинила підтримку inventory для Pages ([Motor1](https://www.motor1.com/news/665056/facebook-marketplace-bans-dealers/about:blank), [Yahoo](https://autos.yahoo.com/facebook-marketplace-no-longer-allows-dealer-ads-191500768.html)). Дату й обсяг уточніть (перевірити).
- **Ціна:** розміщення безкоштовне. Boost платний: бюджет і тривалість обираєте самі, точної ціни в джерелах немає (перевірити).
- **Життєвий цикл:** функція Renew доступна для оголошень старше 7 днів, коли органічна видимість впала. Кнопка є не для всіх типів оголошень. Радять Renew замість повторного постингу: копії виглядають як спам, а точну копію не можна просувати (третинні гайди, [LeadsBridge](https://leadsbridge.com/blog/how-to-boost-facebook-marketplace/)) (перевірити).
- **API/фід:** для авто існує Automotive Inventory Ads у Marketing API з каталогом і фідом CSV/TSV/XML ([Meta docs](https://developers.facebook.com/documentation/ads-commerce/marketing-api/auto-ads/guides/catalog)). Це рекламний каталог для бізнесу, а не органічні оголошення приватника. Для приватної особи API недоступний.
- **Автоматизація:** лише розширення, що заповнюють форму у вашій авторизованій вкладці (див. розділ 3). Вони не є офіційними.
- **Ліди:** найбільший потік у вашому регіоні, але багато "Is this still available?" і скамерів ([ProPublica](https://www.propublica.org/article/facebook-grew-marketplace-to-1-billion-users-now-scammers-are-using-it-to-target-people-around-the-world)). Для авто немає Purchase Protection ([Autoinsurance.com](https://www.autoinsurance.com/faqs/facebook-marketplace-car-what-to-know/)).

### Facebook Groups (купівля/продаж авто в Чикаго)
- **ПП:** так, якщо правила групи дозволяють. Деякі групи вимагають схвалення адміна, забороняють "дилерів" або обмежують кількість постів. Конкретні назви груп я не верифікував, шукайте в самому Facebook за запитами "Chicago cars for sale", "Chicagoland used cars", "Ukrainian Chicago" (перевірити).
- **API:** Groups API закрито. Meta оголосила про це 23.01.2024 в Graph API v19 і вимкнула наприкінці квітня 2024 ([Meta](https://developers.facebook.com/blog/post/2024/01/23/introducing-facebook-graph-and-marketing-api-v19/), [TechCrunch](https://techcrunch.com/2024/02/05/meta-cuts-off-third-party-access-to-facebook-groups-leaving-developers-and-customers-in-disarray/amp)). Планувальники й інтеграції припинили роботу ([Make](https://community.make.com/t/due-to-the-deprecation-of-the-facebook-groups-api-we-make-will-be-discontinuing-our-facebook-groups-app/32624.md)). Чи щось повернулося, не знайдено (перевірити).
- **Автоматизація:** публікація в групи реалістична лише вручну або через розширення, що вставляє текст у вашу вкладку. Інтервали між постами тримайте людськими (розділ 5).
- **Ліди:** теплі, бо аудиторія сама підписана. Це головне місце для ISO-постів "шукаю авто".

### Instagram
- **ПП:** публічної авто-категорії немає. Можна постити фото, Reels, Stories з контактом. Вартість нульова, продажів напряму майже немає (мій висновок, джерел не знайшов) (перевірити). Корисно як візитка: один профіль, де видно всі поточні авто.

### Craigslist
- **ПП:** так, у категорії cars+trucks by owner. Платна: $5 за 30 днів у США ([Craigslist fees](https://www.craigslist.org/about/help/posting_fees)). Для Чикаго окремої ставки не знайдено, довідка каже, що ціни залежать від регіону (перевірити).
- **Життєвий цикл:** 30 днів, продовження за $5 ([The Drive](https://www.thedrive.com/news/27403/craigslist-to-charge-5-to-list-a-car-for-sale-starting-april-15)). Згадка про renew кожні 48 годин походить зі старої пам'ятки бібліотеки ([PDF](https://elmhurstpubliclibrary.org/lib/wp-content/uploads/Craigslist_Basics_Handout_020117WF.pdf)). Чи це діє для платних авто-оголошень, не підтверджено (перевірити). Сторінка [autorepost](https://www.craigslist.org/about/help/autorepost) існує, її умови для авто звірте вручну.
- **Bulk interface:** офіційний RSS-over-HTTPS для платних категорій США, лише для high-volume постерів (сотні оголошень на місяць) за індивідуальним погодженням ([Craigslist](https://www.craigslist.org/about/bulk_posting_interface)). Платний posting account вимагає мінімум $2000 за останні 3 місяці ([довідка](https://www.craigslist.org/about/help/billing/paid-posting-account)). Для приватника це недосяжно. Дилери йдуть через вендорів: [DealerSpike](https://www.dealerspike.com/product/craigslist-posting-tools/), [Auction123](https://www.auction123.com/craigslist), [DealerLink](https://public.dealerslink.com/products/merchandising/craigslist-plus).
- **ToS:** заборонено автоматизований доступ і сторонні програми для постингу ([Terms of Use](https://www.craigslist.org/about/terms.of.use/en)). Craigslist судилася з розробниками auto-posting софту ([Courthouse News](https://www.courthousenews.com/craigslist-seeks-to-stop-auto-posting-software/)). Дублі й overposting ведуть до "ghosting" та бану IP/акаунта ([GoLogin, вторинне](https://gologin.com/blog/craigslist-account-suspended/)). Висновок: на Craigslist лише ручне постування.
- **Ліди:** телефони й email через анонімне релей. Багато скамів, але купівельна аудиторія в Чикаго велика.

### OfferUp
- **ПП:** так, у Cars & Trucks. Одне безкоштовне авто-оголошення на місяць ([довідка](https://help.offerup.com/hc/en-us/articles/360031994412)) (звірте, чи це досі так) (перевірити).
- **Просування:** Promote 1 Day / 3 Days та підписка Promote Plus ([довідка](https://help.business.offerup.com/hc/en-us/articles/26280802432660)). Ціни зі сторонніх джерел: від $1.99 за просування, Promote Plus $19.99/міс або $99.99/рік ([Crosslist blog](https://crosslist.com/blog/offerup-seller-fees)) (перевірити).
- **API:** публічного немає. Є [OfferUp Motors](https://blog.offerup.com/autos) для дилерів.
- **Автоматизація:** crosslisting-інструменти підтримують OfferUp, але авто-категорія може бути обмеженою (перевірити).

### CarGurus
- **ПП:** у США приватні оголошення колись були безкоштовні (старі джерела: $99 при продажі через їхню систему, Featured private listing $19.99 на 14 днів) ([довідка](https://cargurus.helpscoutdocs.com/article/147-feature-private-listings)). Для UK приватні листинги закрили з 27.06.2024 ([UK notice](https://cargurus-uk.helpscoutdocs.com/article/567-discontinuation-of-private-listings-on-cargurus)). Статус у США невідомий (перевірити). Не будуйте на ньому плани, поки не перевірите.
- **Фіди:** dealer-only inventory feeds (деталі не досліджував) (перевірити). Запасний варіант: CarGurus Instant Max Cash Offer як exit.

### Cars.com
- **ПП:** так, безкоштовно, без прихованих платежів ([Cars.com/sell](https://cars.com/sell)). Платежі не обробляє. Аналітики оголошення немає ([Bankrate](https://bankrate.com/loans/auto-loans/sell-your-car-online)) (перевірити).
- **Фід:** dealer-only (перевірити).

### Autotrader
- **ПП:** так, пакети $9 / $29 / $49, оголошення живе до 180 днів ([Autotrader](https://www.autotrader.com/sell-car)). Через Private Seller Exchange додається 0.99% (мін. $99) при продажі. Ціни UK відрізняються, не плутайте.
- **Просування:** вищий пакет дає кращу позицію. Деталі за пакетами звірте на сторінці (перевірити).
- **Фід:** dealer-only.

### Carsforsale.com
- Умов для приватників не знайшов (перевірити). Платформа орієнтована на дилерів, тож приватне розміщення, ймовірно, обмежене. Звірте на сайті.

### KSL Cars
- Це Юта, для Чикаго малокорисно. Ціни приватних оголошень не знайдено (перевірити). Покупець з іншого штату може бути актуальним лише для рідкісних авто.

### eBay Motors
- **ПП:** так. У США є insertion fee і successful listing fee, до 6 авто на рік вважається low volume. Платні апгрейди (10 днів $18, Bold $5), депозит 2.8% ([eBay fees](https://www.ebay.com/help/selling/fees-credits-invoices/fees-selling-vehicles-ebay-motors?id=4127)). Точну суму для вашого авто порахуйте в калькуляторі. Є промо безкоштовного розміщення ([eBay promo](https://pages.ebay.com/promo/2026/vehicles-free-listing-q2/)) (перевірити умови).
- **Корисно:** eBay публікує Motors у Facebook Marketplace ([eBay news](https://www.ebay.com/sellercenter/news/2025-april/facebook-marketplace)) (перевірити, чи стосується авто).
- **API:** є Trading/Inventory API, але для разових авто не потрібен.

### Nextdoor
- Офіційної політики щодо авто не знайдено. Розділ For Sale & Free перейменований на Nextdoor Finds ([Nextdoor](https://about.nextdoor.com/?p=86323)). Чи дозволені авто, перевірте в help center (перевірити). Низька вага, але локальна довіра сусідів.

### TrueCar
- Приватних продавців не знайдено (перевірити). Ймовірно, dealer-only.

### Cars & Bids
- **ПП:** так, подання й лістинг безкоштовні, продавець отримує 100% ціни ([C&B](https://carsandbids.com/sell-car/)). Комісію платить покупець (4.5%, мін. $225, макс. $4500 за офіційною сторінкою) (перевірити). Фокус на сучасних enthusiast-авто (1980-ті і новіші, перевірити).

### Bring a Trailer
- **ПП:** так, після відбору редакцією. Фіксована плата продавця $99 (Classic) або $349, плюс фото-сервіс $250 ([огляд](https://www.drivecaramel.com/blogs/how-to-sell-a-car-on-bring-a-trailer)) (перевірити поточні ціни). Для звичайних авто за $5-15k зазвичай не підходить.

### Hemmings
- Аукціон: $99.95 після прийняття, 5% платить покупець ([огляд](https://www.exoticcartrader.com/blog/hemmings-sell-a-car)). Класифайд: ціни не знайдено (перевірити). Лише класика й колекційні авто.

### Exit-варіанти (швидкий продаж за готівку)
- **Carvana:** виїзд додому, оплата чеком чи депозитом, оффер змінюється день у день.
- **CarMax:** оффер ~2 хв, дійсний 7 днів, візит у магазин.
- **KBB Instant Cash Offer:** виконується в дилерів-партнерів після інспекції, дійсний 7 днів без неділь.
- **Peddle:** орієнтований на старі й пошкоджені авто (деталі не знайдено).
- Джерело: [NerdWallet](https://www.nerdwallet.com/article/loans/auto-loans/online-offers-on-trade-in), [CarEdge](https://caredge.com/guides/best-instant-cash-offer-websites). Тримайте ці офери як "підлогу" ціни: якщо приватні лиди за 7-10 днів не дали більше, ніж офер, беріть офер.

### Telegram/WhatsApp і українські спільноти Чикаго
- Пошук українською не знайшов конкретних груп авто-оголошень у Чикаго. Шукайте самі в Telegram за ключовими словами "Чикаго авто", "Ukrainian Village Chicago" та у Facebook-групах української громади (перевірити). Правила: дозволений один пост на авто, з ціною, VIN-статусом і контактом. Ліди теплі, з довірою, але ціна переговорів нижча.

## 2. Що можна автоматизувати для приватника

| Платформа | Офіційне API/фід | Для приватника |
|---|---|---|
| Facebook Marketplace | Auto ads catalog (рекламний, для бізнесу) | Лише розширення-автозаповнення |
| Facebook Groups | Закрито з квітня 2024 | Лише вручну |
| Craigslist | Bulk RSS, $2000+ мін., hundreds/міс | Лише вручну (ToS забороняє) |
| OfferUp | Немає публічного | Розширення можливі (перевірити) |
| Cars.com, CarGurus, Autotrader, TrueCar | Dealer-фіди | Заповнювати вручну |
| eBay Motors | API існує | Практично не потрібен |

Висновок: єдина реалістична автоматизація приватника є "заповнити форму з шаблону в моїй вкладці", а публікацію натискаєте самі.

## 3. Crosslisting та спеціалізовані інструменти

**Загальні reseller-інструменти** (Vendoo, List Perfectly, Crosslist, Nifty) працюють переважно як Chrome-розширення: вони імпортують і заповнюють форми маркетплейсів у вашому браузері, де ви залогінені, а не через офіційні API. Такі інструменти пропонують імпорт, массову правку, авто-relist, delist при продажі. Ціни в джерелах суперечать, бо порівняння пишуть конкуренти: Vendoo від $14.99 (або $39.99 за Crosslisting Plus за версією Nifty), Crosslist $29.99-$44.99, Nifty від ~$25, бандл Nifty $69.99 ([Nifty vs Vendoo](https://www.nifty.ai/post/vendoo-pricing), [Vendoo blog](https://blog.vendoo.co/how-much-is-crosslist), [Crosslist](https://crosslist.com/blog/vendoo-alternatives)). Підтримка категорії "Авто" в них слабка (перевірити). Зазвичай вони створені для одягу й дрібниць, тож для 1-3 авто на місяць не варті підписки.

**Авто-специфічні Chrome-розширення для Marketplace** (з Chrome Web Store): AutoPosting Pro, Marketplace QuickPost, Dealer Accelerator, Marketplace Autopilot, DealerPost, AutoLister Pro, CarFlow AI та інші ([пошук](https://chromewebstore.google.com/detail/fimmigaknlibhaddaokgemcbejbkajcl)). Типово: беруть дані з сайту дилера, заповнюють форму в вашій вкладці, видаляють проданий автомобіль. Marketplace QuickPost платить лише за нове авто, оновлення й видалення безкоштовні. CarFlow заявляє, що не натискає Publish. Лише Swoopa Reposter згадує авто-репост на Marketplace і Craigslist, але деталі не підтверджено (перевірити). Більшість вимагає сайт дилера як джерело, що вам не підходить, тому перевіряйте, чи є ручне введення. Назви "Dealer Pal", "PostBoss", "Carsforsale Marketplace", Lotlinx я окремо не верифікував (перевірити); Lotlinx, судячи з профілю, дилерська реклама.

Ризик: Facebook може трактувати автоматичне поведінку як неаутентичну. Утримуйте швидкість як у людини.

## 4. Як шукати ISO / "looking for" пости

Специфічних практик дилерів для ISO-постів у пошуку не знайшов, тож це мої рекомендації, а не перевірений факт (перевірити).
- Увійдіть у великі чиказькі групи купівлі/продажу авто і групи української громади, увімкніть сповіщення.
- Шукайте в групі за ключовими словами: "ISO", "looking for", "WTB", "want to buy", "шукаю авто", плюс марка й бюджет.
- Зберігайте пошук Marketplace за моделями й ціновим діапазоном, налаштуйте сповіщення.
- Відповідайте особисто, один раз, з прямою посиланням на ваше оголошення і фактами (рік, пробіг, ціна, статус тайтлу). Не коментуйте під кожним постом шаблоном.
- Дилерський блог зазначає, що в Marketplace багато повторних і несерйозних запитів, тож фільтруйте ([CBT News](https://www.cbtnews.com/why-dealerships-should-use-facebook-marketplace/)).

## 5. Правила Meta щодо спаму й обмежень

- Spam policy охоплює дуже високу частоту постингу й взаємодії, вручну чи автоматично. Обмеження можливі й при нижчій частоті, якщо є ознаки повторюваного контенту чи неаутентичності ([Meta](https://transparency.meta.com/policies/community-standards/spam/)).
- Система страйків: 2-6 страйків дають обмеження окремих функцій (наприклад, постинг у групах) на час, 7 страйків дають добове обмеження створення контенту ([Meta](https://transparency.meta.com/enforcement/taking-action/restricting-accounts/)).
- Числових лімітів Meta не публікує. Анекдотично: ~10-15 репостів у групи на день без бану ([форум Samsung](https://forum.developer.samsung.com/t/promotion-on-facebook/32838)), це ненадійно. Після обмеження радять пауза 48 годин для коментарів ([ChatBlaze](https://chatblaze.freshdesk.com/support/solutions/articles/73000669049-facebook-limited-commenting-or-tagging), [Ayrshare](https://www.ayrshare.com/docs/help-center/technical-support/facebook-or-instagram-account-restricted)).
- Умови Meta щодо автоматизованого збору даних не знайшов (перевірити).
- Практика: різний текст і порядок фото в кожній групі, не більше 3-5 груп на день, один коментар на одну людину, ніяких масових DM.

## 6. Рекомендація

### Пріоритет платформ для Чикаго
1. **Facebook Marketplace** (безкоштовно, найбільший потік). Renew замість повторного постингу.
2. **Facebook Groups**: 2-4 чиказькі групи та 1-2 української громади, ручні пости.
3. **Craigslist**: $5, лише вручну, як другий канал для покупців без Facebook.
4. **OfferUp**: одне безкоштовне авто на місяць, потім Promote за потреби.
5. **Cars.com** (безкоштовно) і **Autotrader** ($9-$49) для більш дорогих авто, де покупець порівнює на спеціалізованих сайтах.
6. **eBay Motors**, якщо авто нестандартне чи далеко за межами міста.
7. **Telegram/WhatsApp** української громади та **Nextdoor** (після перевірки правил).
8. **Cars & Bids / BaT / Hemmings**: лише для цікавих enthusiast-авто.
9. **Exit**: CarMax, Carvana, KBB, Peddle як підлога ціни й запасний вихід на 7-му-10-му день.
10. CarGurus: спершу перевірити, чи є приватні лістинги в США.

### Що автоматизувати (розширення), а що лишити одним ручним кліком
- **Автозаповнення (розширенням або власним шаблоном/текстовим файлом):** заголовок, опис, ціна, пробіг, VIN, контакти, список характеристик. Для Marketplace підійде розширення з ручним вводом даних (QuickPost-типу), з перевіркою цін і умов.
- **Лишити вручну:** натискання Publish, Renew, репост у групи, Craigslist (ToS забороняє автоматизацію), відповіді на ISO-пости, повідомлення покупцям.
- **Не автоматизувати:** коментарі, DM, масові репости. Це шлях до страйків.
- Тримайте одну "мастер-картку" авто: фото в єдиній папці, текст у шаблоні, щоб кожен пост займав 2-3 хв.

### Щоденна рутина (30-40 хвилин)
1. **Ранок (10 хв):** відповісти на всі повідомлення за ніч, позначити проданих/неактуальних.
2. **Ранок (5 хв):** Marketplace: Renew для оголошень старше 7 днів. OfferUp: перевірити, чи не згасла видимість.
3. **День (10 хв):** переглянути ISO-пости в групах і збережених пошуках Marketplace, відповісти на 2-5 релевантних.
4. **Вечір (10 хв):** одне нове оголошення в групах (не більше 3-5 груп на день, різні тексти), перезапис фото при потребі.
5. **Щотижня:** Craigslist (продовжити або перезапостити один раз, вручну), порівняти офери CarMax/Carvana/KBB зі ставкою приватних лідів, знизити ціну при відсутності ліда за 7-10 днів.
6. **Щомісяця:** порахувати кількість проданих авто за рік і порівняти з порогом 5 (див. розділ 0).
