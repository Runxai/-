# Каталог автоаукціонів США для фліпінгу в Chicago (станом на 2026-11-28)

Контекст: фліпер без дилерської ліцензії в Chicago, IL. Купує через аукціонні акаунти партнера-дилера і як public buyer там, де це дозволено. Дослідження зроблене за пошуковими сніпетами; повні сторінки не відкривались (web-fetch агента не було). Усе, що не підтверджено першоджерелом, позначене "(перевірити)". Ціни й комісії змінюються, а дані третіх сторін (брокери, агрегатори) мають комерційний інтерес.

## 1. Короткий висновок

- Реальні офіційні API з пошуком і оцінкою мають лише **Manheim / Cox** (developer.manheim.com). Доступ дає акаунт-менеджер Cox, самостійної реєстрації немає.
- **Біддинг через API ніде публічно не підтверджений.** Manheim Purchases API читає історію покупок, Searches API шукає лоти. Ендпоінту ставок у знайдених документах немає (перевірити з Cox).
- **Copart і IAA публічного API не мають.** Усе "API" навколо них є сторонніми скрейперами та агрегаторами.
- Автоматизація торгів законно зводиться до **max/proxy/pre-bid** у самих платформах, а не до ботів.
- Illinois для не-ліцензованих покупців обмежений. Салвідж на Copart/IAA без ліцензії потребує брокера або дилерського акаунта партнера.

## 2. Зведена таблиця (за корисністю для Chicago-фліпінгу)

| # | Аукціон | Тип | Хто може купувати | Якість | Chicago/Midwest | Офіційний API |
|---|---|---|---|---|---|---|
| 1 | Manheim (OVE, Simulcast, Express) | дилерський wholesale, lease-return, fleet | дилерська ліцензія (акаунт партнера) | висока, найкращий retail-ready | Manheim Chicago (IL) (перевірити адресу) | Так, Cox/Manheim (read-only + seller) |
| 2 | OPENLANE (ex-ADESA/KAR) | дилерський wholesale, online | дилер | висока (лізинг, credit, trade-in) | Midwest-локації (перевірити) | Публічного немає, партнерські інтеграції |
| 3 | ACV Auctions | online дилерський wholesale | дилер (перевіряє через AuctionACCESS) | середня-висока, описи + inspection | по Midwest, доставка | Buying API лише для платформ-партнерів (2022) |
| 4 | Copart | salvage/insurance + clean | public (частково), брокер, дилер | змішана, багато шлаку, є дешеві rebuild-кандидати | кілька ям у Chicago-area, S. Chicago | Немає |
| 5 | IAA (Insurance Auto Auctions, Ritchie Bros) | salvage/insurance, GSA-зони | public з $200/рік (обмежено), брокер, бізнес | як Copart | Chicago-West (IL) та ін. | Немає |
| 6 | CarMax Auctions | dealer wholesale (trade-ins CarMax) | дилерська ліцензія | середня-висока | Midwest-локації (перевірити) | Немає (перевірити) |
| 7 | Ally SmartAuction / Carvana | credit/repo; Carvana-канал | дилер (перевірити) | середня | (перевірити) | Немає даних |
| 8 | America's Auto Auction, EDGE Pipeline, незалежні | дилерські wholesale | дилер | нижча-середня, місцеві трейд-іни | є в IL/IN/WI (перевірити) | Немає |
| 9 | Fleet/rental sales (Enterprise, Hertz, Avis) | fleet/rental | дилер, часть публічні | чесний пробіг, але високий | роздрібні лоти IL | Немає |
| 10 | Government: GovDeals, Public Surplus, GSA (через IAA), iBid Illinois | державний surplus | public | нерівна, дешево, зношені | Chicago/IL | Офіційного API не знайдено (перевірити) |
| 11 | City of Chicago impound/auction | муніципальне | public | шлак/незатребувані | Stony Island yard | Немає |
| 12 | Cars & Bids, Bring a Trailer | online enthusiast | public | висока, але дорого | глобально | Немає |
| 13 | Credit union / repo sites | repo | public/дилер | змішана | локально | залежить |
| 14 | Total Resource Auctions (TRA) | бізнес-ліквідація, fleet | public | змішана (перевірити) | (перевірити) | Немає даних |
| 15 | Брокери: AutoBidMaster, SalvageReseller, A Better Bid, Bid.cars | перепродаж доступу | public | залежить від Copart/IAA | усі | Немає |

## 3. Нотатки по кожному

### Manheim (Cox Automotive)
- Портал: https://developer.manheim.com/apis/marketplace/index.html. Доступ: https://developer.manheim.com/support/accessRequest.html і https://developer.manheim.com/pages/accessAndEnvironments.html. Вимагається Mashery API key зі scope (наприклад search:buyer-seller або search:third-party) через акаунт-менеджера Cox або DataSyndication@coxautoinc.com.
- Searches API: https://developer.manheim.com/apis/marketplace/searches.html. Пошук по Simulcast, OVE, Manheim Express.
- Valuations (MMR): https://developer.manheim.com/apis/marketplace/valuations.html. MMR по VIN, subseries, YMMT, confidence indicator (`include=ci`). Є вимоги до відображення MMR: https://www.coxautoinc.com/terms/wp-content/uploads/sites/3/MMR-Additional_Terms.pdf.
- Purchases API (https://developer.manheim.com/apis/marketplace/purchases.html): лише читання покупок покупця, вікно до 396 днів.
- Seller/Transactions/Offerings API (https://developer.manheim.com/apis/marketplace/transactions.html): для продавців. Ставок через API у знайденому немає.
- Окремі "Industry Internal Use" Additional Terms для кожного API: https://www.coxautoinc.com/terms/ . Ліцензія внутрішня, не для перепродажу даних. Для дилера-партнера нам потрібна його згода й власні credentials.
- Proxy bid (максимальна ставка, платформа торгується за вас, невидима іншим): https://site.manheim.com/en/help/simulcast/simulcast_buyers_guide_en.html. Це ручна функція інтерфейсу.
- Комісії: залежать від ціни (перевірити таблицю на site.manheim.com).

### OPENLANE
- Публічного developer-порталу не знайдено. Існує "OPENLANE Connect" (легкий API для лістингу авто продавцями, https://info.openlane.eu/en/start-to-sell/openlane-connect/, ЄС-сторінка, для США перевірити).
- Інтеграції через дилерські системи: Dominion, Solera Inventory+, CarCollect ( https://carcollect.com/integrations/adesa ). Тобто доступ до листингів можливий лише через партнерський софт дилера.
- Для нас: через акаунт партнера-дилера, ручний біддинг; автобідів немає окрім платформних proxy (перевірити).

### ACV Auctions
- Публічного порталу немає (https://apis.io/providers/acv/). Є "buying API" у Smart Acquisition Manager для дилерських платформ з real-time API-інтеграцією (https://www.autoremarketing.com/ar/technology/acv-highlights-capabilities-smart-acquisition-manager). Тобто це єдиний знайдений кейс **ставок через API**, але для технологічних партнерів, а не для окремого фліпера (дата 2022, перевірити актуальність).
- Верифікація покупців через AuctionACCESS: https://www.acvauctions.com/blog/auctionaccess-for-acv.
- Сильна сторона: детальні inspection-звіти, доставка.

### Copart
- Офіційного API немає. Скрейпери (Apify, ScrapingBee, Decodo) існують; Copart за Imperva. Правове питання: Website ToS і Member Terms (https://copart.com/Content/US/EN/Member-Terms-and-Conditions) включають Image and Data License; точного тексту про автоматизований доступ не підтверджено (перевірити з юристом).
- Хто купує в Illinois: за сторінкою Copart для Illinois, без бізнес-ліцензій потрібен брокер для clean і salvage; дилери/розбірники з dismantler license (https://www.copart.ca/fr-CA/content/us/fr-ca/licensing/united-states/illinois). Також "No License Required" лоти (https://copart.com/content/us/en/landing-page/no-license-required). Брокерський сайт CarProxy каже те саме (https://carproxy.com/regulations/il); AutoBidMaster м'якший (https://blog.autobidmaster.com/?p=12432). Салвідж не реєструється до ремонту й інспекції.
- Біддинг: Preliminary (pre-bid) із максимальною ставкою, далі Virtual Sale; є Buy It Now на частині лотів (перевірити).
- Комісії: на $10k авто приблизно $1,093 (за сторонньою порівнювальною таблицею, перевірити).
- Якість: багато шлаку (flood, fire, frame), але є дешеві cosmetic-damage і clean-title лоти з банків.

### IAA
- Публічного API/buyer API немає в знайденому. Є мобільний застосунок для людей (IAA Buyer app, перевірити функціонал).
- Public buyer: ID + $200/рік (https://www.iaai.com/us/marketing/how-to-register), але IAA прямо попереджає, що в Illinois може знадобитись брокер навіть для салвіджу (https://www.iaai.com/us/Articles/online-car-auctions-who-can-buy). Не-автомобільний бізнес торгує тим самим, що й public.
- Chicago-West: https://iaai.com/us/Locations/511. Specialty Division (IL): https://www.iaai.com/us/Locations/811. EV-аукціони: https://iaai.com/us/Locations/816. Gov Auctions Zones (колишній GSA): https://www.iaai.com/us/Locations/825 .. 828.
- Комісії: https://www.iaai.com/us/Marketing/buyer-fees .

### SCA Auction
- Позиціонується як відкритий для публіки, 170 локацій, живі онлайн-торги, pre-bid, Buy It Now (https://www.autohaulerexchange.com/auto-auction-directory/sca-auctions; дані на 2025-09, перевірити). Chicago-ярду не знайдено (перевірити). Склад: salvage + clean. API немає. Storage $50/день після 2-5 днів.

### CarMax Auctions
- Тільки дилери, реєстрація спрощена в 2026 (https://www.autoremarketing.com/ar/wholesale/carmax-auctions-simplifies-auction-registration-process-for-dealers/). Застосунок для ліцензованих дилерів. Автори API не знайдено (перевірити). Якість добра: власні трейд-іни, що не пройшли retail-відбір CarMax, тобто середній сегмент.

### Ally SmartAuction / Carvana / America's Auto Auction / EDGE Pipeline
- Нічого підтвердженого пошуком (перевірити). EDGE Pipeline - це ПЗ/агрегатор незалежних аукціонів. Незалежні аукціони корисні як локальний канал із торгами людьми й готівкою; API немає (перевірити).

### Fleet (Enterprise, Hertz, Avis)
- Продають через Manheim/OPENLANE і власні лоти. Варіант прямого роздробу для публіки: Enterprise Car Sales. Пробіг вищий, обслуговування документоване. API немає (перевірити).

### Державні й муніципальні
- Chicago: аукціони і tow auctions описані на https://chicago.gov/auctions та https://chicago.gov/city/en/depts/dps/provdrs/auction/svcs/city_of_chicago_onlineauctions.html; yard: 10101 S. Stony Island Ave; авто йде на аукціон після 21 дня на штрафмайданчику (https://chicago.gov/city/en/depts/streets/supp_info/towed_vehicle_information.html). Є пропозиція передати торги приватному аукціонеру (https://www.chicago.gov/content/dam/city/depts/COFA/RevenueResources/COFA_Revenue%20Proposals_Procurement%20Auction.pdf, чи ухвалено - перевірити). Контакт: auctions@cityofchicago.org, 312.745.4140.
- Illinois iBid: https://ibid.illinois.gov. Часто неремонтовані державні авто.
- GovDeals, Public Surplus, GSA: офіційних API не знайдено; скрейпери стороні (Apify). GSA тепер продає через IAA (Gov Auctions Zones).
- Якість: багато "шлаку" (високий знос, службові), але ціни низькі і ліквідація без конкуренції дилерів.

### Enthusiast: Cars & Bids, Bring a Trailer
- Це канал продажу, а не закупівлі масового фліпу: ціни ринкові. C&B ToS забороняють несанкціонований scraping (https://carsandbids.com/terms-of-use, версію перевірити). API: комерційний Old Cars Data (https://www.oldcarsdata.com) з історією ставок BaT і C&B (умови ліцензії перевірити). Classic.com має "lot data ingestion API" (https://www.classic.com/insights/lot-data-ingestion-api-documentation/, призначений для надсилання даних аукціонам, а не для покупців, перевірити).

### Credit union / repo
- Репо-сайти кредитних спілок і банків (Repo Finder тощо): не досліджені глибоко (перевірити). Зазвичай торг у лоб із фіксованою ціною або sealed bid; для public відкрито. API немає.

### TRA
- Не знайдено підтверджень (перевірити). Корисний для fleet-ліквідацій, але нерегулярно.

### Брокери
- AutoBidMaster, SalvageReseller, A Better Bid: http://www.copart.com/AboutBrokers , комісії SalvageReseller $299 або 10% (вільний акаунт), $249 або 5% (річний член) плюс комісії Copart (https://www.salvagereseller.com/terms_and_conditions). AutoBidMaster: комісії змінні (перевірити). Bid.cars - переважно агрегатор історії торгів і доставки. Публічного API у брокерів не знайдено.

### Постачальники даних про історію торгів
- Apibara Vehicle Auction Data API (Copart+IAAI, пошук/VIN/lot/ціни; ціни не знайдено, https://dev.to/apibara-tech/building-vehicle-auction-products-with-copart-and-iaai-data-apis-2j35). Apify-скрейпери від ~$0.7-2.50 за 1000 результатів (https://apify.com/ahmed_jasarevic/copart-scraper.md), неофіційні. Старе: stat.vin, bid.cars (історія, без підтвердженого API; https://stat.vin/help-center/bidding_rules_policies). Ризик ToS: використовувати лише з юридичною перевіркою.

## 4. Що можна автоматизувати з торгами

| Механізм | Платформи | Статус |
|---|---|---|
| Max/proxy-ставка (платформа сама піднімає до ліміту) | Manheim (Proxy bid), Copart (Preliminary bid з максимумом), IAA (pre-bid; перевірити), ACV (перевірити), Cars & Bids/BaT (ручні max-ставки, перевірити) | Легально, офіційна функція. Основний спосіб "автоставок" |
| Buy Now / If Sale | Copart BIN, Manheim (Buy Now/Make Offer), IAA Buy Now (перевірити) | Ручно, швидко |
| Ставки через API | Лише ACV buying API для платформ-партнерів (2022). Manheim: у знайденому немає | Не доступно нам без партнерства |
| Пошук і оцінка через API | Manheim Searches + MMR | Автоматизується; потрібен ключ через дилера/Cox |
| Скрейпінг | Copart, IAA, Cars & Bids та ін. | ToS-ризик, не рекомендується для біддингу |
| Ручне | Живі лейни Manheim, місцеві аукціони, Chicago impound, GovDeals | Ручне |

Практична схема: шукати і оцінювати автоматично (Manheim API через дилера), а ставити обмеження через pre-bid/proxy на платформі. Ботів для ставок не будувати, це порушує ToS і ризикує акаунтом партнера.

## 5. Рекомендований стек для Chicago

1. **Manheim через акаунт партнера-дилера.** Найкраща якість для retail, є MMR і Searches API; надійний.
2. **Copart (через дилера партнера або брокера) для салвіджу/clean-title лотів із pre-bid.** Найбільший обсяг і найнижчі ціни; Illinois потребує дилерського доступу або брокера.
3. **IAA (Chicago-West, Gov Zones).** Другий джерело салвіджу, дублює Copart; GSA-авто - вузька ніша.
4. **ACV Auctions.** Онлайн, з прозорими inspection-звітами, зручно для невеликих партій; верифікація через AuctionACCESS.
5. **OPENLANE і CarMax Auctions.** Додатковий потік дилерських авто; вимагають акаунту партнера.
6. **Місцеві: Chicago impound/iBid/GovDeals.** Низька конкуренція, але потрібен ретельний огляд; це займає мало часу тижнево.
7. **Дані для оцінки: Manheim MMR + Apibara/Apify (обережно щодо ToS).** Для контролю маржі перед ставкою.

Діючі кроки: (1) уточнити з партнером-дилером, чи може він запросити Cox API-ключ; (2) перевірити з юристом ToS Copart/IAA щодо даних; (3) вирішити Illinois-статус через Secretary of State / брокера (перевірити).
