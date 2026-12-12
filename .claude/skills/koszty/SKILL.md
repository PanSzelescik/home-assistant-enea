---
name: koszty
description: Statystyki kosztów energii w integracji enea (costs.py) — cennik z enea_prices przez duck typing, TariffHistory z historii umów, statystyki zewnętrzne kosztów, timing uzupełniania, skróty cen dni i przeliczanie po zmianie cen, _clear_moved_hours, energia oddana i opusty. Użyj przy zmianie costs.py, _async_reprice_costs, _async_inject_missing_costs albo czegokolwiek, co czyta enea_prices.
---

# Koszty energii

Koszty są funkcją opcjonalną — działają, gdy zainstalowana jest `enea_prices`. Jej brak nie powoduje błędów ani ograniczeń.

## Integracja z enea_prices (duck typing)

`find_tariff_group(hass, tariff_name)` w `costs.py` szuka `TariffGroup` z domeny `enea_prices` bez importu modułu:

```python
for entry in hass.config_entries.async_entries(ENEA_PRICES_DOMAIN):
    if (entry.data.get("tariff") or "").casefold() != tariff_name.casefold():
        continue
    tariff = getattr(getattr(entry, "runtime_data", None), "tariff", None)
    if tariff is not None:
        return tariff
```

`enea_prices` nie jest twardą zależnością i nie ma jej w `manifest.json` (poza `after_dependencies`).

Portal skraca niektóre nazwy grup (G12sezON podaje jako `G12sez`). `tariff_group_name` (`connector.py`) zamienia je przez `TARIFF_GROUP_ALIASES` na nazwy z faktury i enea_prices — dla `coordinator.tariff_name` i grup umów. Wszystko, co szuka wpisu enea_prices, bierze nazwę z `coordinator.tariff_name`, nie z surowego `tariffGroupName`; enea_prices też czyta ją z koordynatora. Surowa nazwa zostaje tylko w sensorze `tariff`.

Akcyza: koszty (`_akcyza()`) czytają `AKCYZA` z `sys.modules["custom_components.enea_prices.const"]` — nie mają pod ręką wpisu; rachunek bierze `runtime_data.akcyza`.

## Grupa taryfowa z historii umów

Koszty używają `TariffHistory` (`find_tariff_history`) — obiektu z interfejsem `TariffGroup` (`name`, `periods`, `get_period_for_date`), który dla każdego dnia wybiera cennik grupy z umowy obowiązującej tego dnia (`agreement_tariffs` z `agreements[]` dashboardu: `from`/`to` to lokalne północe w ms, `to` wyłącznie). Grupa inna niż obecna bierze cennik ze swojego wpisu enea_prices; bez wpisu jej dni nie mają ceny (`None`) — koszty G11 liczone strefami G12w są gorsze niż brak kosztów (#19: G11 do 2025-12-12, potem G12W). Dni spoza umów i liczniki bez `agreements[]` dostają obecną grupę. `periods` to suma okresów wszystkich użytych grup. Raport diagnostyczny pokazuje `tariff_groups`. Rachunek dostaje tę samą historię (`replace(cfg, tariff=history)`).

## Statystyki kosztów = statystyki zewnętrzne

Statystyki kosztów używają **`async_add_external_statistics`** z `source=DOMAIN` i `statistic_id` `enea:{meter_code}_{slugify(name)}` (np. `enea:..._koszt_energii_pobrana_dzien`) — jak energia. Nazwa: `get_cost_statistic_name(direction, zone_str)` = `f"Koszt energii {direction} – {zone_display}"`.

**Nigdy `async_import_statistics` (source="recorder")** — podpięcie pod `entity_id` encji z `state_class` sprawiało, że rekorder sam kompilował statystyki tej encji (zwykły `INSERT`), kolidując z naszymi → `UNIQUE constraint failed: statistics.metadata_id, statistics.start_ts`. Rekorder zapisuje wszystkie encje w jednej transakcji, więc jeden konflikt blokował statystyki **wszystkich** encji. Statystyk zewnętrznych rekorder nie kompiluje.

W Energy Dashboard koszt wybiera się przez „Użyj encji śledzącej całkowite koszty” — lista pokazuje statystyki w PLN, w tym `enea:..._koszt_...`.

Koszt energii oddanej = energia oddana × cena brutto kWh strefy × `returned_ratio`; przy opustach cena pomija OZE i kogenerację (należne od całego poboru) oraz opłatę mocową od kWh. Współczynnik (`_returned_cost_ratio`: opusty prosumenta, bez nich 1.0) różny od 1.0 i osobna cena kredytu wchodzą do `price_signatures`, więc zmiana opcji przelicza historię; przy 1.0 skrót jest jak przed opcją.

Kierunek z zerowym zużyciem w całym zakresie jest pomijany — licznik bez PV raportuje dla energii oddanej zera, nie `null`, i powstałaby seria samych `0.00 PLN`. Strażnik (`_has_stored_costs`) decyduje tylko o **założeniu** serii: gdy seria istnieje, zera przechodzą (ciągłość, korekta do zera, przesunięcie najnowszej daty — inaczej awaria portalu importowana jako zera byłaby pobierana przy każdym odświeżeniu).

## Timing wstrzykiwania

Statystyki zewnętrzne nie wymagają encji, więc koszty idą tą samą ścieżką co energia (`_async_inject_days`) — niezależnie od kolejności setupu.

`_async_inject_missing_costs` (przy **każdym** odświeżeniu) uzupełnia brakujące koszty i musi być wołane **przed** wstrzyknięciem nowych dni: wstrzyknięcie doby zapisuje jej koszty, więc historia bez kosztów wyglądałaby na kompletną. Górna granica to ostatni dzień pokryty statystykami energii. `async_get_cost_latest_date` odpytuje recorder po ID ze stref **wszystkich** okresów taryfy (tabela kończy się na sztywnej dacie, po niej nie ma bieżącego okresu).

Zakres wyznacza `async_cost_days_missing`. Górną granicą jest też **ostatni dzień tabeli taryf** — dni po końcu tabeli nie dostaną ceny, więc rosnący zakres wracałby przy każdym odświeżeniu. Dolną domyka `_cost_checked_until` — tylko w pamięci ostatni dzień, który portal zwrócił i którego koszty zapisano (jedyny nośnik postępu dla licznika z samymi zerami); restart HA powoduje jednorazowe ponowne sprawdzenie.

## Zmiana cen dni już policzonych

Ceny z enea_prices mogą się zmienić dla dni dawno policzonych: ceny z umowy z datą wsteczną, wznowiona oferta, poprawiona tabela, wpis dla wcześniejszej grupy. Dla każdego policzonego dnia zapamiętywany jest skrót cen (`price_signatures`: strefa i cena brutto każdej z 24 godzin — łapie zmianę cennika, harmonogramu i świąt) w `Store` `.storage/enea.cost_prices.{entry_id}` (usuwany w `async_remove_entry`), po każdym zapisie kosztów dla całego zakresu.

`PriceSignatureCache` trzyma skróty bieżącej taryfy w pamięci: dolicza tylko brakujące dni, a wszystko od nowa — gdy zmienią się okresy, ceny, umowy, współczynnik opustów albo akcyza.

Przed uzupełnianiem `_async_reprice_costs` porównuje zapisane skróty z bieżącymi od `max(początek tabeli, assemblyDate)` do najnowszej statystyki kosztów. Od pierwszego niezgodnego dnia (`first_repriced_day`) koszty są pobierane z portalu i liczone od nowa; `write_cumulative_series` zaczepia sumę o wpis sprzed zakresu. Skróty zapisywane dla całego zakresu, także dni, których portal nie zwrócił. Odmowa portalu (`EneaApiError`) nie blokuje uzupełniania; przeliczanie nie jest ponawiane do ponownego setupu (`_cost_reprice_failed`). Raport diagnostyczny: `costs_repriced_from`.

Koszty sprzed wprowadzenia skrótów: pierwsze sprawdzenie przyjmuje je takimi, jakie są, i zapisuje ceny bieżącej taryfy. Starsze rozbieżności poprawia `enea.backfill`.

Przeliczenie zapisuje godziny w serii strefy, do której należą **teraz**. Godzina, która zmieniła strefę lub straciła cenę, zostawiłaby stary koszt w poprzedniej serii (podwójnie). Dlatego przeliczanie woła `async_insert_cost_statistics(..., rewrite=True)`: `_clear_moved_hours` sprawdza w każdej serii kosztów kierunku (strefy wszystkich okresów `TariffHistory`) zapisane godziny zakresu i nadpisuje zerem te, które już do niej nie należą; `_shift_later_totals` przesuwa późniejsze sumy.

Strefy: `period.get_zone_at_hour(hour, day=day)` — enea_prices sama wykrywa święta (G12w, C11).

## Automatyczne przeładowanie

`manifest.json` ma `after_dependencies: ["enea_prices"]` — przy starcie HA enea_prices ładuje się pierwsza. `enea_prices` po swoim setupie przeładowuje wpisy Enea z pasującą taryfą (`_async_reload_matching_enea_entries`), więc po jej instalacji nie trzeba ręcznie przeładowywać licznika.
