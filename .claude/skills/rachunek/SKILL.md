---
name: rachunek
description: Szacowanie rachunku w integracji enea (billing.py) — PricesConfig, BillEstimate, wycena godzinowa jak faktura Enea, system opustów prosumenta, opłaty stałe w miesiącach okresu, abonament i opłata handlowa, encje dat odczytu i sensory rachunku z atrybutami. Użyj przy zmianie billing.py, EneaBillSensor, EneaBillDateEntity albo async_recompute_bills.
---

# Szacowanie rachunku (`billing.py`)

`find_prices_config(hass, tariff_name)` zwraca `PricesConfig` (duck-typed z `enea_prices.runtime_data`: `tariff`, `phases`, `annual_kwh`, `billing_months`, `contract_power`; `akcyza` z `runtime_data.akcyza`, dla starszej enea_prices z `sys.modules["custom_components.enea_prices.const"].AKCYZA`, fallback `0.0`).

`async_estimate_bill(hass, meter_code, cfg, start, end)` → `BillEstimate` (metoda jak faktura Enea, ale kWh precyzyjne):
- kWh liczone **godzinowo** z sumarycznych statystyk `Energia pobrana`/`Energia oddana` (`async_hourly_kwh`: `statistics_during_period(..., "hour", types={"change"})` w oknie od północy po `start` do północy po `end`). Każdą godzinę `_add_hours` wkłada do strefy z harmonogramu taryfy i wycenia okresem cennika **jej własnego dnia** — `cfg.tariff` to `TariffHistory`, więc okres pod wcześniejszą grupą ma jej ceny, a zmiana cen w trakcie okresu rozkłada się na części. Statystyki stref z portalu (`Energia pobrana – Pozaszczyt`) **nie** są używane: portal nazywa strefy inaczej niż enea_prices, a po zmianie grupy przez tygodnie oznaczał godziny jako „Bezstrefowo” (#19). Godziny dni bez cennika nie wchodzą do opłat; ich kWh pokazuje `unpriced_kwh`. Strefy okresu z dnia `end` są zawsze na początku (stała kolejność atrybutów, zero dla nieużytej strefy), inne dochodzą za nimi.
- **Sprzedaż energii** netto per strefa = `round(kWh × (zone.energy + cfg.akcyza), 2)`; do sekcji dochodzi opłata sprzedawcy — suma `getattr(monthly, "trade", 0.0)` naliczanych miesięcy (`months`), zaokrąglona na końcu: opłata handlowa oferty, obsługa handlowa C11 albo abonament sprzedawcy od 2.12.2026; `energy_netto` ją zawiera.
- **System opustów** (`net_metering_ratio` = opcja `net_metering`: `none` / `0_8` / `0_7`, `NET_METERING_RATIOS`; pole tylko dla licznika prosumenta — `coordinator.prosumer`, w kroku `configure` `type` z `/user/ppes`, edytowalne, gdy już ustawione; koordynator stosuje je tylko dla prosumenta — `_net_metering`): energia oraz opłaty sieciowa zmienna i jakościowa liczone od `billed_kwh_by_zone` z `settle_net_metering` — energia oddana × współczynnik rozlicza najpierw pobór tej samej strefy, nadwyżka idzie na pozostałe strefy od najwyższej `variable_network` (rozporządzenie o rozliczeniach prosumentów); reszta to `net_metering_left_kwh`. OZE i kogeneracja od całego poboru po bilansowaniu godzinowym, bez opustu. Pozostałe opłaty strefy liczone od całej jej wyceny godzinowej × (rozliczone kWh / pobrane kWh). Bez przenoszenia nadwyżki między okresami. Opłaty stałe bez zmian.
- **Usługa dystrybucji** — składniki zaokrąglane osobno per strefa: `round(kWh × zone.variable_network, 2)`, `quality`, `oze`, `cogeneration`. Grupy C (C11) mają piąty: opłatę mocową od kWh `round(kWh × zone.capacity, 2)` (`getattr` — starsze enea_prices go nie mają), tylko w strefach, gdzie jest naliczana (`capacity_by_zone_netto`, atrybut `capacity_<strefa>_netto`); opusty jej nie pomniejszają (także w `_kwh_price` dla energii oddanej).
- **Opłaty sieciowa stała, mocowa i przejściowa**: taryfa Enea Operator liczy je w miesiącach okresu (pkt 3.1.6), a po dniach dzieli tylko między stare i nowe stawki (pkt 3.3.12). Okno będące pełną liczbą miesięcy (`round(dni / AVERAGE_MONTH_DAYS)` ≥ 1, odchylenie najwyżej `BILLING_PERIOD_TOLERANCE_DAYS`) kosztuje dokładnie tyle miesięcy, rozłożonych po równo na dni (stawka dnia × `miesiące / dni`) — faktura G12 za 07.06–05.08.2026 liczy 2 miesiące, nie 24/30 + 1 + 5/31. Każde inne okno (ucięte zmianą umowy lub grupy, jak 01.01–12.12.2025 w #19, albo trwające) — stawka dnia × `1 / liczba dni miesiąca`. Każdy składnik zaokrąglony na końcu; `distribution_months` = suma miesięcy. Uwzględnia zawieszenie mocowej i zniesienie przejściowej. Brak cennika dnia = brak jego opłat.
- **Abonament i handlowa**: pełne miesiące kalendarzowe po miesiącu poprzedniego odczytu, minimum jeden dla okna w jednym miesiącu (`months`), stawki z ostatniego wycenionego dnia każdego miesiąca. To szacunek; indywidualne zasady oferty mogą się różnić.
- `total_netto = round(energy_netto + distribution_netto, 2)`, `total = round(total_netto × 1.23, 2)` — VAT raz na końcu.
- Gdy dla `end` nie ma cennika — brak szacunku (`None`).

## Encje

Tworzone, gdy `find_tariff_group` znajdzie taryfę w enea_prices.
- Dwie `DateEntity` (`EneaBillDateEntity`, `RestoreEntity`, `_attr_should_poll = False`) — „Data poprzedniego odczytu” i „Data ostatniego odczytu”. Po zmianie wołają `coordinator.async_recompute_bills()`.
- Dwa `EneaBillSensor` — „Szacowany rachunek – poprzedni okres” `(bill_prev_reading, bill_last_reading]` i „– bieżący okres” `(bill_last_reading, yesterday]`. `device_class=MONETARY`, PLN, **bez `state_class`**; `native_value` = `coordinator.bill_estimates[key].total`.
- `async_recompute_bills()` — po zmianie daty i po każdym odświeżeniu, gdy co najmniej jedna data jest ustawiona.

`BillEstimate`: `kwh_by_zone`, `energy_by_zone_netto`, `variable_network_by_zone_netto`, `quality_by_zone_netto`, `oze_by_zone_netto`, `cogeneration_by_zone_netto`, `capacity_by_zone_netto` (grupy C), `trade_fee_netto`, `energy_netto`, `distribution_netto`, `fixed_network_netto`, `fixed_transition_netto`, `fixed_capacity_netto`, `fixed_subscription_netto`, `distribution_months`, `total_netto`, `total` (jedyne brutto = stan sensora), `months`, `start`, `end`, przy opustach `returned_kwh_by_zone`, `billed_kwh_by_zone`, `net_metering_left_kwh` (bez opustów puste / `None`), `unpriced_kwh`.

Atrybuty sensora (w kolejności faktury): `start`, `end`, `months`, `distribution_months` → `kwh_{strefa}`, (opusty: `returned_kwh_{strefa}`, `billed_kwh_{strefa}`), `energy_{strefa}_netto` → `trade_fee_netto` → (opusty: `net_metering_left_kwh`) → (`unpriced_kwh`, gdy > 0) → `energy_netto` → `fixed_network_netto`, `fixed_transition_netto`, `fixed_capacity_netto` → `variable_network_{strefa}_netto`, `quality_{strefa}_netto`, `oze_{strefa}_netto`, `cogeneration_{strefa}_netto` → `fixed_subscription_netto` → `distribution_netto` → `total_netto`.

## Okresy rozliczeniowe z `billingWeekData` (obserwacja)

Sensor `billing_period_start` pokazuje początki okresów (`billing_period_starts`, `connector.py`): `timeFrom` segmentów `billingWeekData[]` trwających co najmniej `BILLING_PERIOD_MIN_SEGMENT` (2 dni), z pominięciem segmentu 0 (początek okna danych = `dateTo − 6 mies.`). Na jednej fakturze („Za okres od 07/06/2026 do 05/08/2026”) potwierdzono, że początek długiego segmentu to pierwszy dzień okresu na fakturze:

```
2026-04-07 → 06-02   długi — początek okna danych, NIE granica okresu
2026-06-02 … 06-07   dzienne
2026-06-07 → 08-02   długi — okres od 07.06
2026-08-02 … 08-06   dzienne
2026-08-06 → 10-01   długi — bieżący okres od 06.08
```

TODO (po potwierdzeniu na kolejnych fakturach): automatycznie ustawiać `bill_prev_reading` / `bill_last_reading` (data = początek okresu − 1 dzień; w przykładzie 2026-06-06 i 2026-08-05), tylko gdy portal pokaże **nową** granicę, żeby nie nadpisywać ręcznej korekty.
