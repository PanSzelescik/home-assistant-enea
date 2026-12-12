---
name: statystyki-energii
description: Import statystyk zewnętrznych energii i mocy w integracji enea — backfill w tle, uzupełnianie przyrostowe, odroczenie na start HA, blokada zapisu, assemblyDate i wymiana licznika, dni bez danych (zerowanie), prosument po bilansowaniu, write_cumulative_series i _shift_later_totals, akcje refresh/backfill. Użyj przy zmianie coordinator.py (krok statystyk), statistics.py, parsing.py albo akcji.
---

# Statystyki energii i mocy

Statystyki historyczne są wstrzykiwane jako **external statistics** (poza encjami) przez `async_add_external_statistics`. Energy Dashboard dostaje dane z prawidłowymi timestampami (pełne godziny) niezależnie od pollingu.

- Coordinator przy każdym odświeżeniu sprawdza aktualność przez `get_last_statistics` — wszystkie aktywne serie (energy_consumed/returned, power_consumed/returned) **równolegle** (`asyncio.gather`), bierze najnowszą datę. Brak danych do wczoraj → pobiera brakujące dni i wstrzykuje.
- **Podczas startu HA krok statystyk jest odraczany** (`_async_update_statistics` przez `async_at_started`, w `_async_update_after_start` razem z wiadomościami). Wątek recordera commituje dopiero po starcie HA, a pierwsze odświeżenie biegnie wewnątrz setupu integracji, na który start czeka — `get_instance(hass).async_block_till_done()` w setupie zakleszcza start („Waiting for integrations to complete setup”). Odczyty przez `async_add_executor_job` recordera działają już w trakcie startu; nie wolno w nim czekać na zapis. Sensory są od razu, statystyki/„Statystyki aktualne do”/rachunki dochodzą po starcie (`async_update_listeners`).
- Backfill przy pierwszym uruchomieniu: zawsze maksymalna historia, jako **background task wpisu** (`config_entry.async_create_background_task`, `_start_backfill`) — nie blokuje pierwszego odświeżenia. HA sam go anuluje przy unload i nie czeka przy zatrzymaniu; `hass.async_block_till_done()` w testach też nie (`wait_background_tasks=True`).
- **Jeden zapis statystyk naraz** (`_statistics_lock`): krok statystyk, import w tle i `enea.backfill` zaczepiają sumy o odczyt z bazy, więc przeplatając się, liczyłyby od sumy, którą drugi zmienia. Import w tle trzyma blokadę cały czas, dlatego odświeżenie sprawdza `_backfill_running` **przed** jej wzięciem i wtedy kroku nie robi; `enea.backfill` czeka.
- **Typ pomiaru włączony później** (opcje): odświeżenie sprawdza najnowszą godzinę każdej serii osobno (`_async_latest_statistics_dates`). Seria bez statystyk, której klucza nie ma w `entry.data[CONF_IMPORTED_STATISTICS]`, dostaje import w tle tą samą ścieżką co pierwszy backfill, tylko dla swoich typów (`keys` w `_fetch_days_backward`/`_fetch_days_forward`/`_fetch_range`). Udany import dopisuje klucze do `imported_statistics`, więc typ, dla którego portal nie ma nic (same `null`), nie wraca. Wpisy sprzed tej zmiany nie mają klucza — jednorazowy import. Luk po wyłączeniu i ponownym włączeniu typu nie uzupełniamy automatycznie — od tego jest `enea.backfill`.
- „Ile się da”: znane `assemblyDate` — od montażu do wczoraj jednym zakresem; nieznane — cofaj się chunkami 180-dniowymi, stop gdy początek chunka ma 7 kolejnych dni bez danych.
- Pobieranie przez **range endpoint**, chunki `RANGE_FETCH_CHUNK_DAYS = 180` sekwencyjnie, w chunku 2–4 żądania **równolegle** (po jednym na typ pomiaru).
- `split_range_response` (`parsing.py`) grupuje sloty po **rzeczywistej dacie** z `integrationEnd` (nie blokami po 24) → odporne na DST. Wynik to per-day dicty `{"values": [...], "zones": [...]}` jak single-day. Kod bierze **dłuższe** z `values`/`valuesToTable`. Czas slotu liczy `slot_start_dt(entry)` z `integrationEnd`; wyjątek — doba 25 h (`_merge_repeated_hours`, skill `api-portalu`).
- **Prosumenci — dane po bilansowaniu.** Licznik prosumenta (`type == PPE_TYPE_PROSUMER`, czyli 2) ma w portalu przełącznik „przed / po bilansowaniu”; fakturę rozlicza się z tych drugich. `_data_source` prosi o `DataSource.AFTER_BALANCING` dla energii (`BALANCED_MEASUREMENT_TYPES`); dla mocy portal ich nie ma.
  - Dane po bilansowaniu pojawiają się razem z danymi przed (#19), więc brakujący dzień czeka na zera tyle samo — `MISSING_DAY_GRACE_DAYS`.
  - Uzupełnianie przyrostowe startuje od najnowszej godziny serii po bilansowaniu — moc sięgająca wczoraj nie może udawać aktualnej energii.
  - Historia zaimportowana wcześniej przed bilansowaniem jest **jednorazowo importowana od nowa** (w tle); po udanym backfillu `entry.data[CONF_BALANCED_HISTORY] = True`. Ten zapis nie przeładowuje wpisu, bo opcje przeładowuje `OptionsFlowWithReload`, a nie update listener — nie przywracaj listenera.
  - W czasie backfillu w tle odświeżenia nie robią uzupełniania przyrostowego.
- `has_data` zwraca `False`, gdy odpowiedź ma wyłącznie `null`. Zera to dane (zerowe zużycie). Dane starego licznika filtruje `strip_pre_assembly_slots` na poziomie godzin, nie `has_data`.
- **Dni bez danych** — portal czasem trwale nie publikuje dnia. `assemble_days` (`parsing.py`, wołane z `_fetch_range`) ma `zero_fill_stale`/`grace_days`: dzień młodszy niż `MISSING_DAY_GRACE_DAYS` (3) jest pomijany; starszy — wstrzykiwany z zerami (`zero_fill_missing_day` nadpisuje `null` na `0.0` w istniejących slotach), logowane INFO jednym wpisem na pobranie. Dzięki temu luka nie zeruje sumy kolejnych dni. Ponowny `enea.backfill` zawsze odpytuje API i nadpisuje wyzerowany dzień prawdziwymi danymi. Import w tle przy znanym `assemblyDate` (`_fetch_days_forward(..., skip_leading_gaps=True)`) nie zeruje dni sprzed pierwszego dnia z danymi — historia portalu może zaczynać się dużo później niż montaż (#19: licznik od 2022-09-01, dane od 2024-01-01). Skanowanie wsteczne bez `assemblyDate` celowo używa `zero_fill_stale=False` — wykrywa początek historii po prawdziwym braku danych.

## Dolna granica — assemblyDate

Coordinator trzyma `_assembly_datetime: datetime | None` — montaż aktywnego licznika (wpis w `meters[]` bez `disassemblyDate`), lokalnie; `assemblyDate` z API w ms.

- `_fetch_days_forward` i `_fetch_range`: `start_date = max(start_date, assembly_date)`.
- `_fetch_days_backward` przy znanej dacie deleguje do `_fetch_days_forward(assembly_date, yesterday)`.

`strip_pre_assembly_slots(day, day_data, assembly)` (`parsing.py`) usuwa w dniu montażu sloty zaczynające się przed pełną godziną montażu (porównuje `slot_start_dt`, nie `timeId`):

```
timeId N = godzina (N-1):00–N:00
montaż o 12:13 → cutoff = 12 → wyrzuca timeId 1–12 (0:00–12:00), zostawia 13+ (12:00 wzwyż)
```

Stosuje ją `assemble_days`, które odrzuca też doby sprzed dnia montażu (licznik z marca 2026 ma zera dzień przed montażem, a w dniu montażu do jego godziny sloty ze `status: 2`).

Wyjątek (#66): gdy którykolwiek slot sprzed godziny montażu, w dowolnej serii doby, jest niezerowy, doba zostaje cała. Zera zostawia poprzedni licznik bez zdalnego odczytu (MT174) — to nie zużycie. Gdy licznik AMI zastępuje AMI, portal pokazuje prawdziwe odczyty starego — energia tego samego PPE. Statystyki sprzed poprawki uzupełnia `enea.backfill` dla dnia wymiany. Doby sprzed dnia montażu są odrzucane zawsze. Dotyczy wszystkich ścieżek, także kosztów.

## Nazwy statystyk

`enea:{meter_code}_{slugified_name}`, np. `enea:590310600000000001_energia_pobrana`; strefy: `..._energia_pobrana_dzien`, moc: `..._moc_pobrana[_strefa]` (kW), analogicznie oddana. Nazwy stref są **dynamiczne** — z `zones[].name` odpowiedzi API; kod nie zakłada konkretnej taryfy. Budowa: `get_statistic_id(meter_code, name)` w `statistics.py`.

W Energy Dashboard dodaje się statystyki zewnętrzne `enea:...`, nie sensory energii.

**Sensory energii** (`consumption_total`/`generation_total`, `consumption_zone{i}`/`generation_zone{i}` z nazwami z `ppeZones[]` bez kodu OBIS — `zone_name`) powstają z `currentValues[]` dashboardu, tylko dla włączonych kierunków (`fetch_consumption`/`fetch_generation`). Atrybut `source` = `statistic_id` statystyki zewnętrznej z tą samą energią: panel energii od HA 2026.12 podpowiada każdą encję energii spoza dashboardu, ale pomija encję, której `source` już na nim jest (konwencja `utility_meter`). Raport diagnostyczny maskuje `source` (`mask_ppe`).

## Zapis serii skumulowanej (deduplikacja)

`_inject_cost_series` (`costs.py`) i `_inject_energy_series` (`statistics.py`) budują tylko `StatisticMetaData`; zapis wykonuje wspólne `write_cumulative_series`. Różnią się tym, co godzina raportuje jako `state`: energia — odczyt kWh godziny, koszt — sumę narastającą (`state_is_running_total`).

`write_cumulative_series` zaczepia sumę o statystykę tuż przed `series[0]`, nie o najnowszy wpis — inaczej ponowny import pokrytego zakresu doliczyłby go do siebie. Punktu szuka `_total_before`: najpierw krótkie okno, potem coraz szersze (`ANCHOR_SEARCH_WINDOWS_DAYS`). Ostatnie zapytanie jest celowo nieograniczone od dołu: seria strefowa ma tylko godziny swojej strefy, a nieopublikowany dzień powiększa lukę, więc każde stałe okno w końcu trafiłoby w pustkę i wyzerowało sumę.

`async_add_external_statistics` aktualizuje wpis o tym samym starcie **wyłącznie dla przekazanych wpisów**. Gdy ponowny import zwróci inne wartości (dzień z zerami opublikowany później, korekta Enei, zakres starszy niż historia), wpisy po zakresie niosłyby sumę od starych wartości — seria spadałaby, a HA czyta spadek sumy jako wymianę licznika. Dlatego `_shift_later_totals` dodaje różnicę nowej i poprzedniej sumy końcowej zakresu do wszystkich późniejszych wpisów. Przy niezmienionych danych różnica 0 — nic nie jest doczytywane ani zapisywane.

## Statystyki aktualne do

`coordinator.statistics_until` — lokalna data najnowszej godziny we wszystkich aktywnych seriach (`_async_latest_statistics_date`). Odświeżana w każdym `_async_update_data` po `async_block_till_done()` recordera; dni z backfillu w tle pojawią się w kolejnym odświeżeniu.

## Akcje

Rejestruje je `async_setup` (raz), nie wpis — wywołanie bez załadowanego licznika nic nie robi zamiast „action not found”. Schematy `SERVICE_*_SCHEMA` (`cv.date`, `days_back` 1–`BACKFILL_MAX_DAYS_BACK`); koniec przed początkiem → `ServiceValidationError` (`end_before_start`). Docierają tylko do wpisów `LOADED`. W `__init__.py` nie importuj nazwy `date` z `datetime` — przesłania podmoduł platformy `date` (`tests/test_platform_rules.py`).

- `enea.refresh` — natychmiastowe pobranie dashboardu i uzupełnienie statystyk do wczoraj.
- `enea.backfill` — import dowolnego zakresu (`device_id`, `start_date`, `end_date` = domyślnie wczoraj, `days_back`; bez parametrów 30 dni). Nie aktualizuje sensorów. Koszty zakresu zapisuje od nowa z `rewrite=True`.
