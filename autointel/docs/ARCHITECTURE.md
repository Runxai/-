# Архітектура

```
              ┌────────────── ДЖЕРЕЛА ──────────────┐
 Copart/IAA CSV │ MarketCheck API │ NHTSA (free) │ NMVTIS (VinAudit) │ ручне: чеки, текст оголошень
              └───────┬─────────────┬──────────────┬──────────────────┘
                      ▼             ▼              ▼
               connectors/*  →  ingest.py  (upsert + snapshot + HistoryEvent на кожен факт)
                                    │
        ┌───────────────────────────┼─────────────────────────────┐
        ▼                           ▼                             ▼
  AuctionLot                 Listing + ListingSnapshot      HistoryEvent (append-only, VIN)
        │                           │                             │
        └──────► analytics: valuation → deal (max bid) → risk → scoring ◄── history/engine
                                    │
             ┌──────────────┬───────┴──────┬──────────────┬─────────────┐
             ▼              ▼              ▼              ▼             ▼
          alerts      tracking (після   market       marketing      compliance
       (Telegram…)     аукціону)      (сегменти)   (пости, лендінги) (ліміт продажів)
                                    │
                         web/app.py (дешборд + JSON API)   llm.py (Fable / Sonnet / Haiku)
```

## Принципи

1. **Кожен факт — подія.** Будь-яке спостереження (лот, оголошення, зміна ціни, ТО, тайтл)
   пишеться як `HistoryEvent(vin, date, type, odometer, price, source, confidence)`. Звіти
   похідні, руками не редагуються. Так історія росте автоматично з моніторингу ринку.
2. **Snapshots, а не перезапис.** `ListingSnapshot` фіксує ціну/пробіг/статус кожного разу.
   Звідси: дні до продажу, знижки, перевиставлення, «ціна угоди» (остання ціна перед зникненням).
3. **Правила в YAML.** Збори, бали ризику, проблемні моделі, ліміти — у `config/rules.yaml`.
   Підлаштовуєте під свій досвід без коду.
4. **Цифри — детерміновані, судження — LLM.** Макс. ставку рахує формула; Fable 5.2 дає
   експертну оцінку та корекцію у відсотках, яку ви бачите окремо.
5. **Легальні джерела.** Офіційні API, ліцензовані фіди, експорт із власного кабінету.

## Формула максимальної ставки

```
resale     = retail_clean × factor(exit_title)          # clean 1.0, rebuilt 0.75, salvage 0.55
costs(bid) = fee(bid) + broker + transport + repair×(1+buffer) + recon + title
             + rebuilt_inspection + rebuild_partner + holding×days
profit     = resale − bid − costs(bid)
max_bid    = max bid: profit ≥ max(min_profit, margin × total_cost)    # бінарний пошук, крок $25
```
Ремонт: якщо є оцінка страхової — 55% від неї (б/у запчастини, своя робота), інакше
таблиця за типом пошкодження + надбавки (подушки, не заводиться, немає ключів).

## Скоринг
`score = 100 × (0.45·економіка + 0.25·ліквідність + 0.30·(1−ризик)) × впевненість_оцінки^0.25`,
ризик ≥ 70 → завжди PASS. Ліквідність — з реальних днів до продажу в регіоні, якщо є ≥3 продажі.

## Розгортання
- Старт: SQLite + `python -m autointel serve` на домашньому ПК / VPS за $5.
- Регулярні задачі (cron):
  `*/30 * * * * python -m autointel alerts` · `0 6 * * * python -m autointel crawl-marketcheck --pages 20 --mark-removed`
- Ріст: `AUTOINTEL_DB_URL=postgresql+psycopg://…` (SQLAlchemy, схема та сама), черга задач
  (RQ/Celery) для конекторів, об'єктне сховище для фото.

## Розширення
- Новий майданчик/аукціон → клас у `connectors/` (`ListingSource.search` / `AuctionSource.lots`).
- Нове правило алерту → запис `AlertRule` (JSON-критерії описані в `alerts/rules.py`).
- Новий канал публікацій → `marketing/channels.py`.
