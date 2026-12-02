# AGENTS.md — Enea Licznik Integration

## Konwencje ogólne

- Wszystkie stałe konfiguracyjne i behawioralne trzymaj w **`const.py`** — nie definiuj stałych modułowych w innych plikach, jeśli mają szerszy kontekst.
- Zachowuj w `const.py` następującą kolejność sekcji:
  1. **Integration identity** — `DOMAIN`, `PLATFORMS`, `DEFAULT_NAME`
  2. **API URLs** — `BASE_URL`, `URL_*`
  3. **Config entry keys** — `CONF_*`
  4. **Defaults** — `DEFAULT_*`
  5. **Statistics API** — `MEASUREMENT_ID_*`, `MeasurementType`, `Resolution`, `DataSource`, `PPE_TYPE_PROSUMER`, `BACKFILL_*`, `RANGE_FETCH_CHUNK_DAYS`
- Każda nowa funkcja, metoda i klasa musi mieć **docstring**.
- **„Teraz” i „dziś” wyłącznie z zegara HA:** `dt_util.now()` / `dt_util.now().date()`, nigdy `date.today()`, `datetime.now()`, `datetime.today()` ani `datetime.utcnow()`. HA trzyma swoją strefę w `dt_util` i nie ustawia strefy procesu — instalacja Container/Core bez `TZ` działa w UTC, więc przez pierwsze godziny po polskiej północy zegar procesu wskazuje wczoraj. Ta sama zasada obowiązuje w enea_prices (`C:\Git\home-assistant-enea-prices`), żeby obie integracje widziały ten sam dzień; pilnuje jej `tests/test_clock.py` (AST) w obu repo. Do pomiaru odstępów czasu wolno `time.monotonic()`.
- **Stan encji koordynatora przypisuj do pól `_attr_*`, nie licz go we właściwości z `@cached_property`.** HA unieważnia swoje buforowane właściwości encji (`native_value`, `is_on`, `extra_state_attributes`, …) tylko przy przypisaniu odpowiadającego pola `_attr_*`, a `CoordinatorEntity._handle_coordinator_update()` jedynie wywołuje `async_write_ha_state()` — `@cached_property` zostawia więc pierwszą wartość aż do restartu. Wzorzec w integracji: metoda `_update_attrs()` liczy stan z `coordinator.data` i przypisuje `_attr_*`; woła ją `__init__` oraz nadpisane `_handle_coordinator_update()` (przed `super()`). Zwykłe `@property` też działa (np. `EneaBillSensor`), ale Pyright zgłasza wtedy `reportIncompatibleVariableOverride`.
- **Logi i raport diagnostyczny trafiają do publicznych zgłoszeń na GitHubie** (czytać je może także Enea). Nigdy nie loguj pełnego numeru PPE ani wewnętrznego ID licznika z Portalu Odbiorcy Enea (`meter_id`): numer PPE i `statistic_id` przepuszczaj przez `mask_ppe()` (`connector.py`, skraca do `…1234`), a `meter_id` pomijaj. `meter_id` siedzi w URL-ach żądań, a niektóre wyjątki aiohttp (`ContentTypeError`, `TooManyRedirects`, `InvalidURL`) cytują pełny URL — tekst takiego wyjątku przepuszczaj przez `hide_meter_id()` i nie łańcuchuj go (`from None`), bo traceback z `exc_info` przywróciłby URL. `mask_ppe()` tego nie wyłapie (`meter_id` ma mniej niż 10 cyfr). Nowe pola identyfikujące odbiorcę dopisuj do `TO_REDACT` w `diagnostics.py`. ID zgłoszeń w Naprawach buduj z `entry_id`, nie z PPE ani `meter_id`.
- **Nie loguj wyjątków z `exc_info=True`** — traceback idzie wtedy do logu bez maskowania, a błąd rekordera cytuje `statistic_id` (numer PPE). Loguj `masked_traceback(err)` (`connector.py`): pełny traceback z `mask_ppe` i `hide_meter_id`. Ruff zgłasza wtedy BLE001 przy `except Exception` — oznacz `# noqa: BLE001`.
- **Platformy deklarują `PARALLEL_UPDATES = 0`**, a encje spoza koordynatora (`EneaBillDateEntity`) mają `_attr_should_poll = False` — domyślnie HA odpytywałby je co 30 s.
- **Nie twórz metod będących wyłącznie wrapperami** — jeśli metoda X robi tylko `return await self.Y()`, spłaszcz X i Y w jedną metodę. Wyjątek: gdy HA wymusza nazwę metody jako punkt wejścia (np. `async_step_reauth` z `entry_data`), użyj rozróżnienia po zawartości parametru zamiast tworzyć osobną metodę `_confirm`.

- **README jest dla użytkownika**: po polsku, zwięźle — co integracja daje i co ma zrobić użytkownik. Szczegóły działania (formaty ID, atrybuty, zasady obliczeń, CI) trafiają do `AGENTS.md`, a instrukcje dla współtwórców (testy, pokrycie) do `CONTRIBUTING.md`. Sekcja instalacji jest między znacznikami `<!-- ha-marketplace:exclude-start/end -->` — Marketplace ma własny przycisk instalacji.

## Konwencje nazewnictwa

- Zawsze używaj **"Portal Odbiorcy Enea"** (z wielkiej litery) — nigdy "portal Enea" ani "portal". Dotyczy tekstów UI, tłumaczeń, komentarzy i dokumentacji.
- W angielskich tekstach: **"Portal Odbiorcy Enea"** (nazwa własna, bez tłumaczenia), np. "from the Portal Odbiorcy Enea".

## Przegląd projektu

Niniejszy projekt to custom component dla Home Assistant integrujący liczniki zdalnego odczytu (AMI) Enea Operator przez nieoficjalne REST API Portalu Odbiorcy Enea.

## Struktura projektu

```
custom_components/enea/
├── __init__.py      — setup/unload entry, EneaAccount (wspólny klient i wiadomości konta w `hass.data[DOMAIN][username]`), EneaRuntimeData, EneaConfigEntry, _matching_coordinators, serwisy refresh/backfill
├── connector.py     — klient HTTP (EneaApiClient, _request helper — GET albo POST z JSON-em; każde żądanie logowane na poziomie debug: metoda, ścieżka z ukrytym ID licznika, status, rozmiar, czas; get_notifications), wyjątki, get_active_meter(), infer_phases(), billing_period_starts(), agreement_tariffs() (grupy taryfowe umów z datami), tariff_group_name() (nazwa grupy jak na fakturze i w enea_prices), zone_name() (nazwa strefy z `ppeZones` bez kodu OBIS), mask_ppe(), hide_meter_id() (ukrywa ID licznika w ścieżce i w tekście błędów), format_address()
├── coordinator.py   — EneaUpdateCoordinator: dane sensorów + pobieranie/wstrzykiwanie statystyk, _async_inject_days, async_backfill, _async_reprice_costs (przeliczanie kosztów po zmianie cen), sprawdzanie wiadomości konta (`EneaNotifications`, `None` przy wyłączonej opcji); klient API jako self.client; diagnostics_state() dla raportu diagnostycznego
├── notifications.py — EneaNotifications (wiadomości konta z Portalu Odbiorcy Enea → powiadomienia HA, Store z widzianymi ID), should_show, notification_message, storage_key
├── config_flow.py   — EneaConfigFlow: krok "user", "select_meter", "configure", reconfigure, reauth; EneaOptionsFlow; _validate_options, _async_validate_and_update_credentials
├── sensor.py        — EneaSensor, EneaEnergySensor, EneaBillSensor, SENSOR_DESCRIPTIONS, _address_attrs, _meter_model_attrs, _get_reading_date, _han_port_state, _switch_state_attrs, EneaStatisticsDateSensor
├── binary_sensor.py — EneaBinarySensor, BINARY_SENSOR_DESCRIPTIONS: diagnostyczne transmisja z licznikiem i dostępność portu HAN
├── issues.py        — async_update_issues (nieznany model licznika, z danymi dashboardu), async_update_installation_issues (niezgodne z licznikiem fazy / okres rozliczeniowy / przedział rocznego zużycia w enea_prices, w kroku statystyk), async_update_prices_setup_issue + async_prices_supports (enea_prices zainstalowana i zna grupę, ale bez wpisu), async_delete_issues
├── repairs.py       — InstallationRepairFlow (zapis wartości z licznika we wpisie enea_prices), PricesSetupRepairFlow (przejście do config flow enea_prices przez `next_flow`), async_create_fix_flow
├── date.py          — EneaBillDateEntity (Platform.DATE): edytowalne daty odczytu z RestoreEntity
├── billing.py       — PricesConfig, BillEstimate, find_prices_config, async_estimate_bill, async_hourly_kwh, _add_hours, settle_net_metering; szacowanie rachunku z godzinowych statystyk energii
├── installation.py  — DetectedInstallation, async_detect_installation, detect_billing_months, latest_reading_day, capacity_bracket: ustawienia enea_prices (fazy, okres rozliczeniowy, roczne zużycie) wyliczone z danych licznika
├── parsing.py       — czyste funkcje bez zegara, sieci i stanu HA: has_data, slot_start_dt, split_range_response (+ _merge_repeated_hours — powtórzona godzina doby 25 h), zero_fill_missing_day, strip_pre_assembly_slots, assemble_days (odpowiedzi zakresowe wszystkich typów pomiaru → doby do importu + lista dni wyzerowanych); `_fetch_range` koordynatora tylko pobiera odpowiedzi i je tu przekazuje
├── statistics.py    — async_insert_historical_statistics, _collect_series, _inject_energy_series, _inject_power_series, write_cumulative_series + _shift_later_totals (wspólny zapis serii skumulowanej dla energii i kosztów), async_statistics_overview (przegląd serii licznika do raportu diagnostycznego)
├── costs.py         — cost_series + CostSeries (czysta wycena godzin jednego kierunku w strefach taryfy), async_insert_cost_statistics, async_get_cost_latest_date, async_cost_days_missing, price_signatures + first_repriced_day (skróty cen dni), _inject_cost_series, _clear_moved_hours, get_cost_statistic_name, find_tariff_group, TariffHistory + find_tariff_history (cennik grupy z umowy obowiązującej danego dnia)
├── diagnostics.py   — async_get_config_entry_diagnostics (z wymuszonym odświeżeniem): stan koordynatora (`diagnostics_state()`: m.in. ostatnie uruchomienie i błąd kroku statystyk, dni wypełnione zerami od restartu, wiadomości: `EneaNotifications.diagnostics()` — ostatni sprawdzony dzień, liczba widzianych, pokazanych i czekających na „przeczytane”, błąd; bez treści), stany encji (`_entity_states`, kluczowane kluczem encji, nie `entity_id` — ten zawiera PPE; bez `friendly_name`; stan i atrybuty sensora adresu ukryte), instalacja (`installation`: wartości wykryte przez `DetectedInstallation` ze źródłami vs ustawione w enea_prices), konfiguracja enea_prices z zasięgiem tabeli taryf (`_prices_coverage`: `covered_until`, okresy), przegląd statystyk (`async_statistics_overview`, ID zamaskowane) i dane z dashboardu (`billingWeekData` tylko z energią czynną, `measurementId` 1/2); TO_REDACT + _redact_meter_data ukrywają dane logowania, adres, numer PPE, `meter_id`, `id`/`name` na najwyższym poziomie oraz `id` w `meters[]`/`agreements[]`, `serialNumber`, `agreementNumber` (ID i nazwy stref zostają). HA sam dokłada wersje HA i integracji, strefę czasową i otwarte zgłoszenia z Napraw
├── services.yaml    — definicja akcji "refresh" i "backfill"
├── const.py         — DOMAIN, URLs, klucze konfiguracji, stałe statystyk, stałe kosztów (ENEA_PRICES_DOMAIN, UNIT_COST, COST_ZONE_DISPLAY, VAT_RATE, BILL_KEY_*)
├── manifest.json    — metadane integracji (wymagane przez HA/Marketplace/hassfest)
└── translations/
    ├── en.json      — angielski (kopia strings.json)
    └── pl.json      — polski
```

**Kluczowa zasada podziału źródeł danych:**
- `/consumptionDashboard/ppe/{id}` → **wyłącznie sensory** (aktualne odczyty, info o liczniku)
- `/consumption/{id}/...` → **wyłącznie statystyki** (dane historyczne godzinowe, resolution=2)

## Architektura statystyk

Statystyki historyczne są wstrzykiwane jako **external statistics** (poza systemem encji HA) przez `async_add_external_statistics`. Dzięki temu Energy Dashboard może wyświetlać dane z prawidłowymi timestampami (godzinowa granularność — HA wymaga pełnych godzin dla external statistics) niezależnie od częstotliwości pollingu.

- Coordinator co każde odświeżenie sprawdza aktualność statystyk przez `get_last_statistics` — odpytuje wszystkie aktywne serie (energy_consumed/returned, power_consumed/returned) **równolegle** (`asyncio.gather`) i bierze najnowszą datę.
- Jeśli nie ma danych do wczoraj — pobiera brakujące dni i wstrzykuje.
- **Podczas startu HA krok statystyk jest odraczany** (`_async_update_statistics` przez `async_at_started`, w `_async_update_after_start` razem ze sprawdzeniem wiadomości). Wątek recordera zaczyna przetwarzać kolejkę (i commitować) dopiero po starcie HA, a pierwsze odświeżenie biegnie wewnątrz setupu integracji, na który start czeka — `get_instance(hass).async_block_till_done()` wołane w setupie zakleszcza start HA („Waiting for integrations to complete setup”). Zapytania odczytu przez `async_add_executor_job` recordera działają już w trakcie startu; nie wolno w nim czekać na zapis. Dane z dashboardu i sensory są dostępne od razu, statystyki/„Statystyki aktualne do”/rachunki dochodzą po starcie (`async_update_listeners`).
- Backfill przy pierwszym uruchomieniu: zawsze pobiera maksymalną dostępną historię. Odbywa się jako **background task wpisu** (`config_entry.async_create_background_task`, `_start_backfill`) — nie blokuje pierwszego odświeżenia koordynatora, sensory stają się dostępne natychmiast. HA sam anuluje go przy unload wpisu i nie czeka na niego przy zatrzymaniu; `hass.async_block_till_done()` w testach też go nie czeka (`wait_background_tasks=True`).
- **Jeden zapis statystyk naraz** (`_statistics_lock` koordynatora): krok statystyk odświeżenia, import w tle i akcja `enea.backfill` zaczepiają sumy o to, co zwróci odczyt z bazy, więc przeplatając się, liczyłyby od sumy, którą drugi właśnie zmienia. Import w tle trzyma blokadę przez cały czas, dlatego odświeżenie sprawdza `_backfill_running` **przed** jej wzięciem i wtedy kroku nie robi; akcja `enea.backfill` czeka.
- **Typ pomiaru włączony później** (opcje): odświeżenie sprawdza najnowszą godzinę każdej aktywnej serii osobno (`_async_latest_statistics_dates`). Seria bez żadnych statystyk, której klucza nie ma w `entry.data[CONF_IMPORTED_STATISTICS]`, dostaje import w tle tą samą ścieżką co pierwszy backfill, tylko dla swoich typów (`keys` w `_fetch_days_backward`/`_fetch_days_forward`/`_fetch_range`). Udany import (także pierwszy) dopisuje klucze do `imported_statistics`, więc typ, dla którego Portal Odbiorcy Enea nie ma nic (same `null`), nie wraca przy każdym odświeżeniu. Wpisy sprzed tej zmiany nie mają klucza — seria bez statystyk dostaje wtedy jednorazowy import. Luki po wyłączeniu i ponownym włączeniu typu (seria ma statystyki, ale starsze) nie są uzupełniane automatycznie — od tego jest `enea.backfill`.
- "Ile się da" = gdy `assemblyDate` jest znane — fetch od daty montażu do wczoraj jednym zakresem; gdy nieznane — cofaj się chunkami 180-dniowymi, zatrzymaj gdy początek chunka zawiera 7 kolejnych dni bez danych.
- Pobieranie danych odbywa się przez **range endpoint** (`/consumption/{id}/{startDate}/{endDate}/{mtype}/{resolution}`), który zwraca dane za wiele dni naraz. Zakres jest dzielony na chunki `RANGE_FETCH_CHUNK_DAYS = 180` dni przetwarzane sekwencyjnie; w każdym chunku 2–4 żądania HTTP są wysyłane **równolegle** (`asyncio.gather`) — po jednym na typ pomiaru. Wydajność: ~2s na 6 miesięcy, ~5.5s na rok.
- Odpowiedź range endpoint to płaska lista slotów godzinowych. **Liczba slotów na dobę NIE jest stała** — w dniu zmiany czasu doba ma 23 lub 25 godzin (API nie dopełnia do 24). `split_range_response` (`parsing.py`) grupuje sloty po **rzeczywistej dacie** wyliczonej z `integrationEnd` (a nie po sztywnych blokach 24) → odporne na DST. Wynik to per-day dicty `{"values": [...], "zones": [...]}` identyczne ze strukturą single-day, więc `has_data`, `_collect_series` i koszty nie wymagają zmian. Godziny są w `valuesToTable`; dla dłuższego zakresu `values` zawiera sumy dzienne, tygodniowe albo miesięczne (zob. „Endpoint statystyk historycznych — zakres dat”) — kod bierze **dłuższe** z pól `values`/`valuesToTable`. Dokładny czas slotu liczy `slot_start_dt(entry)` z `integrationEnd` (nie z `timeId`) — patrz niżej.
- **Doba 25 h (zmiana czasu na zimowy)** to wyjątek od zaufania do `integrationEnd` (zrzut 2026-10-25): `valuesToTable` ma tylko 24 sloty po godzinie ściennej (`timeId` 1–24), a druga 02:00–03:00 przychodzi osobno w `valuesWinterToTable` (`valuesWinter` przy krótkim zakresie) z tym samym `timeId` 3. `integrationEnd` pierwszej 01:00–02:00 i 02:00–03:00 jest o godzinę za późno (jak w czasie zimowym), więc 01:00 zostawała pusta, pierwsza 02:00 zderzała się z powtórzoną, a powtórzona godzina przepadała. `_merge_repeated_hours` wstawia powtórzony slot za slot o tym samym `timeId` i nadaje wszystkim slotom doby kolejne rzeczywiste godziny od lokalnej północy (tylko gdy liczba slotów równa się długości doby). Lokalne `datetime` z tą samą strefą porównują się po czasie ściennym, z pominięciem `fold`, więc obie godziny 02:00 są dla `==`, `<`, `hash` i `sorted` tą samą godziną — sortuj i porównuj godziny po `.timestamp()`.
- Manualny backfill dowolnego zakresu dat: akcja `enea.backfill` (patrz Akcje).
- **Prosumenci — dane po bilansowaniu.** Licznik prosumenta (`type == PPE_TYPE_PROSUMER`, czyli 2, w dashboardzie i `/user/ppes`) ma w Portalu Odbiorcy Enea przełącznik „Dane przed bilansowaniem” / „Dane po bilansowaniu”; fakturę rozlicza się z tych drugich. `_data_source` w koordynatorze prosi o `DataSource.AFTER_BALANCING` dla energii pobranej i oddanej (`BALANCED_MEASUREMENT_TYPES`) — dla mocy portal ich nie ma, więc moc idzie jak dotąd, bez źródła. Szczegóły:
  - Dane po bilansowaniu pojawiają się razem z danymi przed bilansowaniem (potwierdzone przez zgłaszającego w #19), więc brakujący dzień czeka na zera tyle samo — `MISSING_DAY_GRACE_DAYS`.
  - Uzupełnianie przyrostowe startuje od najnowszej godziny serii po bilansowaniu, nie wszystkich serii — moc sprzed bilansowania sięgająca wczoraj nie może udawać aktualnej energii.
  - Historia zaimportowana wcześniej z danych przed bilansowaniem jest **jednorazowo importowana od nowa** (ta sama ścieżka co pierwszy backfill, w tle); po udanym backfillu prosumenta `entry.data[CONF_BALANCED_HISTORY] = True`. Ten zapis nie przeładowuje wpisu, bo opcje przeładowuje `OptionsFlowWithReload`, a nie update listener — nie przywracaj listenera.
  - W czasie backfillu w tle odświeżenia nie robią przyrostowego uzupełniania (backfill sam zapisuje wszystko do wczoraj, z kosztami).
- `has_data` zwraca `False` gdy odpowiedź API zawiera wyłącznie wartości `null` (`if item.get("value") is not None`). Zera są traktowane jako dane (zerowe zużycie) — dni z zerowym zużyciem są importowane. Filtrowanie danych starego licznika odbywa się przez `strip_pre_assembly_slots` na poziomie godzin (godziny z odczytami poprzedniego licznika AMI zostają), nie przez `has_data`.
- **Dni bez danych (`has_data() == False`)** — Portal Odbiorcy Enea czasem w ogóle nie publikuje danych za dany dzień (potwierdzone przypadki trwałych dziur, nie tylko opóźnień). `assemble_days` w `parsing.py` (wołane przez `_fetch_range` w `coordinator.py`) obsługuje to przez parametry `zero_fill_stale`/`grace_days`: dzień bez danych młodszy niż `MISSING_DAY_GRACE_DAYS` (`const.py`, domyślnie 3 dni) jest pomijany jak dotychczas (dane zwykle pojawiają się wcześnie rano następnego dnia — patrz niżej); dzień starszy jest traktowany jako trwale brakujący i wstrzykiwany z wyzerowanymi wartościami — logowane na poziomie INFO jednym wpisem na pobranie (liczba dni i zakres), bo to trwały zapis zer widoczny w Energy Dashboard (`zero_fill_missing_day` — nadpisuje `null` na `0.0` w istniejących slotach, nie tworzy sztucznych slotów) zamiast być pomijany. Dzięki temu luka nie zeruje skumulowanej sumy kolejnych dni w `write_cumulative_series` (zob. sekcja Architektura kosztów). Ponowne uruchomienie `enea.backfill` dla tego samego zakresu zawsze odpytuje API na nowo i nadpisuje wyzerowany dzień prawdziwymi danymi, jeśli się później pojawią. Import w tle przy znanym `assemblyDate` (`_fetch_days_backward` → `_fetch_days_forward(..., skip_leading_gaps=True)`) nie zeruje dni sprzed pierwszego dnia z danymi — historia w Portalu Odbiorcy Enea może zaczynać się dużo później niż montaż (dane po bilansowaniu prosumenta z #19: licznik od 2022-09-01, dane od 2024-01-01), a wtedy powstawały miesiące zerowego zużycia. Luki po pierwszym dniu z danymi są zerowane jak zwykle. Skanowanie wsteczne w `_fetch_days_backward` (gdy `assemblyDate` jest nieznane) celowo używa `zero_fill_stale=False` — polega na prawdziwym braku danych, żeby wykryć granicę początku historii licznika.

### Dolna granica fetchowania — assemblyDate

Coordinator przechowuje `_assembly_datetime: datetime | None` — pełny timestamp montażu aktywnego licznika w lokalnej strefie czasowej (wpis w `meters[]` bez `disassemblyDate`). Pole `assemblyDate` z API jest w ms od epoki. Data jest dostępna jako `self._assembly_datetime.date()`.

**Dolna granica na poziomie dni:**
- `_fetch_days_forward` i `_fetch_range`: `start_date = max(start_date, self._assembly_datetime.date())` — nie fetchuje dni sprzed montażu
- `_fetch_days_backward` (tryb "ile się da", assembly date znane): deleguje do `_fetch_days_forward(assembly_date, yesterday)` — nie potrzeba cofania

**Filtr godzinowy dla dnia montażu — `strip_pre_assembly_slots`:**

Dzień montażu jest fetchowany, ale zawiera dane zarówno starego (godziny przed montażem), jak i nowego licznika (godziny po montażu). Funkcja `strip_pre_assembly_slots(day, day_data, assembly)` (`parsing.py`) usuwa z odpowiedzi API dla dnia montażu sloty zaczynające się przed pełną godziną montażu (porównuje `slot_start_dt`, nie `timeId`):

```
timeId N = godzina (N-1):00–N:00
montaż o 12:13 → cutoff = 12 → wyrzuca timeId 1–12 (0:00–12:00), zostawia 13+ (12:00 wzwyż)
```

Stosuje ją `assemble_days`, które odrzuca też całe doby sprzed dnia montażu (licznik z marca 2026 ma w Portalu Odbiorcy Enea zera dzień przed montażem, a w dniu montażu do jego godziny sloty ze `status: 2`).

Wyjątek (#66): gdy którykolwiek slot sprzed godziny montażu, w dowolnej serii doby, ma wartość niezerową, doba zostaje cała. Zera zostawia poprzedni licznik bez zdalnego odczytu (MT174 w fixture'ach) — to nie jest zużycie. Gdy jeden licznik AMI zastępuje drugi, Portal Odbiorcy Enea pokazuje przed montażem prawdziwe odczyty starego licznika. To energia tego samego PPE, bez której doba byłaby za niska (energia i koszty). Zera takiego licznika też są prawdziwe, więc zostają we wszystkich seriach. Statystyki zapisane przed poprawką uzupełnia `enea.backfill` dla dnia wymiany (`_shift_later_totals` przesuwa późniejsze sumy). Doby sprzed dnia montażu dalej są odrzucane także po wymianie licznika AMI.

Dotyczy wszystkich ścieżek: inicjalny backfill, uzupełnianie luk, koszty (`_async_inject_missing_costs` korzysta z `_fetch_days_forward`).

### Nazwy statystyk

Format: `enea:{meter_code}_{slugified_name}`, np. `enea:590310600000000001_energia_pobrana`.

| Nazwa | statistic_id (przykład) | Jednostka |
|-------|-------------------------|-----------|
| Energia pobrana | `enea:..._energia_pobrana` | kWh |
| Energia pobrana – Dzień | `enea:..._energia_pobrana_dzien` | kWh |
| Energia pobrana – Noc | `enea:..._energia_pobrana_noc` | kWh |
| Energia oddana | `enea:..._energia_oddana` | kWh |
| Moc pobrana | `enea:..._moc_pobrana` | kW |
| Moc pobrana – Dzień | `enea:..._moc_pobrana_dzien` | kW |
| (analogicznie oddana) | | |

Nazwy stref (`Dzień`, `Noc`, …) są **dynamiczne** — pobierane z pola `zones[].name` w odpowiedzi API. Kod nie zakłada żadnej konkretnej taryfy (działa z G11, G12, G13 i innymi).

## Architektura kosztów

Koszty energii są funkcją opcjonalną — integracja współpracuje z zewnętrzną integracją `enea_prices`, jeśli jest zainstalowana. Brak `enea_prices` nie powoduje żadnych błędów ani ograniczeń funkcjonalności.

### Grupa taryfowa z historii umów

Koszty nie używają samego cennika obecnej grupy, tylko `TariffHistory` (`find_tariff_history` w `costs.py`) — obiekt z interfejsem `TariffGroup` (`name`, `periods`, `get_period_for_date`), który dla każdego dnia wybiera cennik grupy z umowy obowiązującej tego dnia (`agreement_tariffs` z `agreements[]` dashboardu: `from`/`to` to lokalne północe w ms, `to` wyłącznie). Grupa inna niż obecna bierze cennik ze swojego wpisu enea_prices (`find_tariff_group`); bez wpisu jej dni nie mają ceny (`None`) — koszty G11 wyliczone strefami i stawkami G12w są gorsze niż brak kosztów (#19: G11 do 2025-12-12, potem G12W). Dni spoza umów i liczniki bez `agreements[]` dostają obecną grupę, więc ich skróty cen są identyczne jak przed zmianą. `periods` to suma okresów wszystkich użytych grup (zbiór stref dla `async_get_cost_latest_date`). Raport diagnostyczny pokazuje `tariff_groups` (zakresy, grupa, czy ma cennik). Szacowany rachunek dostaje tę samą historię (`async_recompute_bills`: `replace(cfg, tariff=history)`).

### Integracja z enea_prices (duck typing)

`find_tariff_group(hass, tariff_name)` w `costs.py` wyszukuje obiekt `TariffGroup` z domeny `enea_prices` przez duck typing — bez importu modułu. Wzorzec:

```python
for entry in hass.config_entries.async_entries(ENEA_PRICES_DOMAIN):
    if (entry.data.get("tariff") or "").casefold() != tariff_name.casefold():
        continue
    tariff = getattr(getattr(entry, "runtime_data", None), "tariff", None)
    if tariff is not None:
        return tariff
```

Dzięki temu `enea_prices` nie jest twardą zależnością i integracja nie wymaga wpisu w `manifest.json`.

Portal Odbiorcy Enea skraca niektóre nazwy grup (G12sezON podaje jako `G12sez`). `tariff_group_name` (`connector.py`) zamienia je przez `TARIFF_GROUP_ALIASES` (`const.py`) na nazwy z faktury i enea_prices — stosowane do `coordinator.tariff_name` i grup umów (`agreement_tariffs`). Wszystko, co szuka wpisu enea_prices, bierze nazwę z `coordinator.tariff_name`, nie z surowego `tariffGroupName`; enea_prices też czyta ją z koordynatora. Surowa nazwa zostaje tylko w sensorze `tariff`.

### Statystyki kosztów = statystyki zewnętrzne (jak energia)

Koszt energii oddanej to energia oddana × cena brutto kWh strefy × `returned_ratio`; przy opustach cena pomija OZE i kogenerację, które pozostają należne od całego poboru. Osobna cena kredytu jest częścią `price_signatures`, więc zmiana podstawy przelicza historię (`_returned_cost_ratio` koordynatora: współczynnik opustów prosumenta, bez niego 1.0). Współczynnik różny od 1.0 wchodzi do skrótu cen (`price_signatures`), więc zmiana opcji przelicza historię kosztów; przy 1.0 skrót jest taki jak przed wprowadzeniem opcji.

Kierunek, dla którego cały przetwarzany zakres ma zerowe zużycie, jest pomijany — licznik bez fotowoltaiki raportuje dla energii oddanej zera, a nie `null`, więc `has_data()` je akceptuje i powstałby szereg kosztowy złożony z samych `0.00 PLN`. Strażnik (`_has_stored_costs`) decyduje wyłącznie o **założeniu** serii, nie o jej kontynuacji: gdy dla kierunku istnieją już statystyki kosztów, zera przechodzą normalnie — utrzymują ciągłość serii, pozwalają skorygować dzień do zera i przesuwają najnowszą datę kosztów (bez tego kilkudniowa awaria portalu, importowana jako dni wyzerowane, byłaby pobierana ponownie przy każdym odświeżeniu).

Statystyki kosztów używają **`async_add_external_statistics`** z `source=DOMAIN` i `statistic_id` w formacie `enea:{meter_code}_{slugify(name)}` (np. `enea:..._koszt_energii_pobrana_dzien`) — **dokładnie jak statystyki energii**. Nazwa budowana jest przez `get_cost_statistic_name(direction, zone_str)` = `f"Koszt energii {direction} – {zone_display}"`, więc `statistic_id` powstaje przez wspólne `get_statistic_id(meter_code, name)` ze `statistics.py`.

**Dlaczego nie `async_import_statistics` (source="recorder") jak wcześniej:** podpięcie statystyk pod `statistic_id` będący `entity_id` encji z `state_class` powodowało, że **rekorder HA sam kompilował** długoterminowe statystyki dla tej encji (zwykły `INSERT`), kolidując z naszymi wstrzyknięciami → `UNIQUE constraint failed: statistics.metadata_id, statistics.start_ts`. A że rekorder zapisuje wszystkie encje w jednej transakcji, jeden taki konflikt wywalał `session.flush()` i blokował zapis statystyk **wszystkim** encjom (nie tylko Enea). Statystyki zewnętrzne nie są powiązane z encją, więc rekorder ich nigdy nie kompiluje — problem znika u źródła.

W Energy Dashboard koszt wybierasz przez **„Użyj encji śledzącej całkowite koszty"** — lista pokazuje statystyki w walucie HA (PLN), w tym zewnętrzne `enea:..._koszt_...` (z `name` jako etykietą, np. „Koszt energii pobrana – Dzień").

### Timing wstrzykiwania kosztów

Statystyki zewnętrzne **nie wymagają** istnienia encji w rejestrze, więc wstrzykiwanie kosztów może iść tą samą ścieżką co energia (`_async_inject_days`) podczas pierwszego odświeżenia lub backfillu w tle — niezależnie od kolejności setupu. Nie ma już mechanizmu `_pending_cost_days`/`set_pending`.

`_async_inject_missing_costs` (wołane z `_async_fetch_and_inject_stats` przy **każdym** odświeżeniu) uzupełnia brakujące koszty. Musi być wołane **przed** wstrzyknięciem nowych dni: wstrzyknięcie doby zapisuje też jej koszty, a to samo w sobie sprawia, że najnowsza statystyka kosztowa sięga wczoraj — historia bez żadnych kosztów wyglądałaby wtedy na kompletną. Górną granicą jest ostatni dzień pokryty przez statystyki energii, a nie „wczoraj". `async_get_cost_latest_date` odpytuje recorder po stat IDs wyliczonych ze stref **wszystkich** okresów taryfy — nie wymaga rejestrów encji ani okresu obowiązującego dziś (tabela taryf kończy się na sztywnej dacie, a po niej nie ma żadnego bieżącego okresu).

Zakres dni do pobrania wyznacza `async_cost_days_missing` w `costs.py` (coordinator tylko pobiera i wstrzykuje). Górną granicą jest **ostatni dzień pokryty przez tabelę taryf**, a nie „wczoraj": dni po końcu tabeli nie dostaną ceny, więc ich pobranie nie przesunęłoby najnowszej statystyki kosztów i ten sam — rosnący z dnia na dzień — zakres wracałby przy każdym odświeżeniu. Dolną granicę domyka `_cost_checked_until` — trzymany wyłącznie w pamięci ostatni dzień, na który Portal Odbiorcy Enea odpowiedział i którego koszty zostały zapisane (jedyny nośnik postępu dla licznika z samymi zerami, który nie buduje żadnej serii kosztów); restart HA zapomina znacznik, więc historia jest wtedy jednorazowo sprawdzana ponownie.

### Zmiana cen dni już policzonych

Uzupełnianie kosztów patrzy tylko za najnowszą statystykę kosztów, a ceny z `enea_prices` mogą zmienić się dla dni dawno policzonych: ceny z umowy z datą wsteczną, wznowiona oferta, poprawiona tabela taryf, dodany wpis dla wcześniejszej grupy taryfowej (zob. „Grupa taryfowa z historii umów”). Dlatego dla każdego policzonego dnia zapamiętywany jest skrót cen (`price_signatures` w `costs.py`: strefa i cena brutto każdej z 24 godzin, więc łapie zmianę cennika, harmonogramu stref i świąt) w `Store` `.storage/enea.cost_prices.{entry_id}` (usuwany w `async_remove_entry`). Zapis następuje po każdym zapisie kosztów (`_async_inject_days`, uzupełnianie, przeliczanie) dla całego przetworzonego zakresu dni.

Skróty bieżącej taryfy trzyma w pamięci `PriceSignatureCache` (`costs.py`): liczy tylko dni, których jeszcze nie ma, a wszystko od nowa — gdy zmienią się okresy cennika, ich ceny, umowy, współczynnik opustów albo akcyza.

Przy każdym odświeżeniu, przed uzupełnianiem, `_async_reprice_costs` porównuje zapisane skróty ze skrótami bieżącej taryfy w zakresie od `max(początek tabeli, assemblyDate)` do najnowszej statystyki kosztów. Od pierwszego niezgodnego dnia (`first_repriced_day`) koszty do najnowszej statystyki są pobierane z Portalu Odbiorcy Enea i liczone od nowa; `write_cumulative_series` zaczepia sumę o wpis sprzed zakresu, więc seria zostaje ciągła. Skróty zapisywane są dla całego zakresu, także dla dni, których portal nie zwrócił — inaczej ten sam zakres byłby pobierany przy każdym odświeżeniu. Odmowa portalu (`EneaApiError`) nie blokuje uzupełniania; przeliczanie nie jest wtedy ponawiane aż do ponownego setupu wpisu (`_cost_reprice_failed`). Początek ostatniego przeliczenia widać w raporcie diagnostycznym (`costs_repriced_from`).

Koszty zapisane, zanim powstały skróty (pierwsze uruchomienie po aktualizacji), nie mają skrótów, a ich ceny są nie do odtworzenia. Pierwsze sprawdzenie przyjmuje je takimi, jakie są, i zapisuje dla nich ceny bieżącej taryfy, zamiast pobierać całą historię licznika. Starsze rozbieżności poprawia ręcznie akcja `enea.backfill`.

Przeliczenie zapisuje godziny w serii strefy, do której należą **teraz**. Gdy godzina zmieniła strefę (inna grupa taryfowa, zmiana harmonogramu wstecz) albo straciła cenę, jej stary koszt zostałby w serii poprzedniej strefy i liczył się podwójnie. Dlatego przeliczanie woła `async_insert_cost_statistics(..., rewrite=True)`: `_clear_moved_hours` sprawdza w każdej serii kosztów kierunku (strefy wszystkich okresów `TariffHistory`), które godziny zakresu ma zapisane, i nadpisuje zerem te, które już do niej nie należą. Seria nadal trzyma wyłącznie godziny swojej strefy (zera tylko tam, gdzie był wpis), a `_shift_later_totals` przesuwa późniejsze sumy.

### Obsługa świąt (G12w)

Koszty są obliczane przez `period.get_zone_at_hour(hour, day=day)` — `enea_prices` wykrywa polskie święta automatycznie na podstawie przekazanej daty (biblioteka `holidays`). Dla taryf bez harmonogramu tygodniowego (G11, G12) parametr `day` nie ma wpływu na wynik.

### Deduplikacja przy backfill

`_inject_cost_series` w `costs.py` i `_inject_energy_series` w `statistics.py` budują tylko `StatisticMetaData`, a sam zapis serii skumulowanej wykonuje wspólne `write_cumulative_series` w `statistics.py`. Obie serie różnią się wyłącznie tym, co godzina raportuje jako własny `state`: energia — odczyt kWh za tę godzinę, koszt — sumę narastającą (parametr `state_is_running_total`).

`write_cumulative_series` zaczepia sumę o statystykę tuż przed `series[0]`, a nie o najnowszy wpis serii — inaczej ponowne wstrzyknięcie pokrytego zakresu doliczyłoby go do samego siebie. Punktu zaczepienia szuka `_total_before`: najpierw w krótkim oknie przed zakresem, potem w coraz szerszych (`ANCHOR_SEARCH_WINDOWS_DAYS`), żeby nie czytać całej serii dla jednego wiersza. Ostatnie zapytanie jest celowo nieograniczone od dołu: seria strefowa zawiera tylko godziny swojej strefy, a dzień nieopublikowany w Portalu Odbiorcy Enea powiększa lukę jeszcze bardziej, więc każde stałe okno prędzej czy później trafiłoby w pustkę i po cichu wyzerowało sumę.

`async_add_external_statistics` aktualizuje wpis o tym samym czasie rozpoczęcia, ale **wyłącznie dla przekazanych wpisów**. Gdy ponowny import zwróci inne wartości niż zapisane (dzień wstrzyknięty zerami, opublikowany w Portalu Odbiorcy Enea później; korekta danych po stronie Enei; zakres starszy niż cała zapisana historia), wpisy po zakresie nadal niosłyby sumę naliczoną od starych wartości — seria spadałaby na styku, a HA czyta spadek sumy jako wymianę licznika. Dlatego `_shift_later_totals` dodaje różnicę między nową a poprzednią sumą końcową zakresu do wszystkich późniejszych wpisów. Godzinowe wartości własne pozostają nietknięte, więc cały ogon przesuwa się o tę samą wartość. Przy niezmienionych danych różnica wynosi 0 i nic nie jest doczytywane ani zapisywane.

### Szacowanie rachunku (billing.py)

`find_prices_config(hass, tariff_name)` zwraca `PricesConfig` (duck-typed z `enea_prices.runtime_data`: `tariff`, `phases`, `annual_kwh`, `billing_months`; `akcyza` z `runtime_data.akcyza`, a dla starszej enea_prices z `sys.modules["custom_components.enea_prices.const"].AKCYZA`, fallback `0.0`). Koszty (`_akcyza()` w `costs.py`) nadal czytają stałą z modułu — nie mają pod ręką wpisu.

`async_estimate_bill(hass, meter_code, cfg, start, end)` → `BillEstimate` (metoda jak faktura Enea, ale kWh precyzyjne):
- kWh liczone **godzinowo** z sumarycznych statystyk `Energia pobrana`/`Energia oddana` (`async_hourly_kwh`: `statistics_during_period(..., "hour", types={"change"})` w oknie od północy po `start` do północy po `end`; rekorder liczy `change` od ostatniej sumy przed oknem). Każdą godzinę `_add_hours` wkłada do strefy z harmonogramu taryfy i wycenia okresem cennika **jej własnego dnia** — `cfg.tariff` to `TariffHistory`, więc okres pod wcześniejszą grupą (np. G11) ma ceny tej grupy, a zmiana cen w trakcie okresu rozkłada się na części. Statystyki stref nazwanych przez Portal Odbiorcy Enea (`Energia pobrana – Pozaszczyt` itd.) **nie** są używane: portal nazywa strefy inaczej niż enea_prices („Pozaszczyt” vs „Poza szczytem”), a po zmianie grupy taryfowej przez tygodnie oznaczał godziny jako „Bezstrefowo” (#19) — rachunek z tych statystyk gubił oba przypadki. Godziny dni bez cennika (grupa bez wpisu enea_prices) nie wchodzą do żadnej opłaty; ich kWh pokazuje `unpriced_kwh`. Strefy okresu z dnia `end` są zawsze na początku (stała kolejność atrybutów, zero dla nieużytej strefy), inne (np. „Dzień” z G11) dochodzą za nimi.
- **Sprzedaż energii** netto per strefa = `round(kWh × (zone.energy + cfg.akcyza), 2)`;
  do sekcji dochodzi opłata handlowa — suma `getattr(monthly, "trade", 0.0)` naliczanych miesięcy (`months`, zob. abonament niżej), zaokrąglona na końcu —
  niezerowa tylko przy cenach z umowy w `enea_prices` (oferta rynkowa), `energy_netto` ją zawiera.
- **System opustów** (`net_metering_ratio` = opcja `net_metering`, tylko prosument): energia oraz opłaty sieciowa zmienna i jakościowa liczone od `billed_kwh_by_zone` z `settle_net_metering` — energia oddana (godzinowo z `Energia oddana`, strefy jak wyżej) × współczynnik rozlicza najpierw pobór tej samej strefy, nadwyżka idzie na pozostałe strefy od najwyższej `variable_network` (rozporządzenie o rozliczeniach prosumentów); reszta to `net_metering_left_kwh`. OZE i kogeneracja są liczone od całego poboru po bilansowaniu godzinowym, bez opustu. Pozostałe opłaty strefy liczone są od całej jej wyceny godzinowej × (rozliczone kWh / pobrane kWh), więc godziny zachowują swoje ceny w tej samej proporcji. Bez przenoszenia nadwyżki między okresami (ważność 12 miesięcy, najpierw najstarsza energia). Opłaty stałe bez zmian.
- **Usługa dystrybucji** — cztery składniki zaokrąglane osobno per strefa: `round(kWh × zone.variable_network, 2)`, `round(kWh × zone.quality, 2)`, `round(kWh × zone.oze, 2)`, `round(kWh × zone.cogeneration, 2)`. Grupy C (C11) mają piąty: opłatę mocową od kWh `round(kWh × zone.capacity, 2)` (`getattr` — starsze enea_prices go nie mają), tylko w strefach, gdzie jest naliczana (`capacity_by_zone_netto`, atrybut `capacity_<strefa>_netto`); jak OZE i kogeneracyjnej opusty jej nie pomniejszają (także w `_kwh_price` dla energii oddanej).
- Opłaty sieciowa stała, mocowa i przejściowa: taryfa Enea Operator liczy je w miesiącach okresu rozliczeniowego (pkt 3.1.6), a dzieli po dniach tylko między stare i nowe stawki (pkt 3.3.12). Okno będące pełną liczbą miesięcy (`round(dni / AVERAGE_MONTH_DAYS)` ≥ 1, odchylenie najwyżej `BILLING_PERIOD_TOLERANCE_DAYS`, bo dzień odczytu się przesuwa) kosztuje dokładnie tyle miesięcy, rozłożonych po równo na dni (stawka każdego dnia × `miesiące / dni`) — faktura G12 za 07.06–05.08.2026 liczy 2 miesiące, nie 24/30 + 1 + 5/31. Każde inne okno (okres ucięty zmianą umowy lub grupy, jak 01.01–12.12.2025 w #19, albo jeszcze trwający) — stawka każdego wycenionego dnia × `1 / liczba dni miesiąca`. Każdy składnik zaokrąglony na końcu; `distribution_months` podaje sumę miesięcy. Uwzględnia historyczne zawieszenie mocowej i zniesienie przejściowej. Brak cennika dnia = brak jego opłat. Abonament i handlowa: pełne miesiące kalendarzowe po miesiącu poprzedniego odczytu, minimum jeden dla okna w jednym miesiącu (`months`), stawki z ostatniego wycenionego dnia każdego miesiąca. Jest to szacunek; indywidualne zasady oferty i podział wcześniej pobranych opłat mogą się różnić.
- `total_netto = round(energy_netto + distribution_netto, 2)`, `total = round(total_netto × 1.23, 2)` — VAT doliczany raz na końcu.
- Okres cennika z dnia `end` ustala kolejność stref; gdy dla `end` nie ma cennika — brak szacunku (`None`).

`coordinator.async_recompute_bills()` oblicza dwa okresy:
- **poprzedni**: `(bill_prev_reading, bill_last_reading]`
- **bieżący**: `(bill_last_reading, yesterday]`

Wywoływana: po zmianie daty przez użytkownika (z `EneaBillDateEntity.async_set_value`) i po każdym odświeżeniu danych, gdy co najmniej jedna data jest ustawiona.

### Instalacja wykryta z licznika (installation.py)

`enea_prices` pyta użytkownika o trzy cechy instalacji, od których zależą opłaty miesięczne: liczbę faz (składnik stały stawki sieciowej), długość okresu rozliczeniowego (opłata abonamentowa) i roczne zużycie (przedział opłaty mocowej). `async_detect_installation` wylicza je z danych Portalu Odbiorcy Enea i statystyk, każdą ze źródłem; nic nie zmienia w ustawieniach. Wynik trzyma `coordinator.detected_installation` (`DetectedInstallation`), liczony w kroku statystyk po odczycie `statistics_until` (roczne zużycie czyta świeżo uzupełnione statystyki). Krok statystyk biegnie przed przypisaniem `coordinator.data` albo długo po nim (start HA), więc dane dashboardu bierze z `_dashboard_data`, ustawianego przy każdym pobraniu. Raport diagnostyczny pokazuje wynik w sekcji `installation` obok wartości z enea_prices.

- **Fazy** — `infer_phases` (model licznika, w drugiej kolejności moc umowna).
- **Okres rozliczeniowy** — odstęp dwóch ostatnich początków okresów z `billingWeekData` (źródło `billing_periods`), w drugiej kolejności odstęp dat odczytu z encji rachunku (`reading_dates`). Liczba miesięcy = `round(dni / 30,44)`; wynik spoza `BILLING_PERIOD_MONTHS` (1, 2, 6, 12) albo odstęp odbiegający od pełnych miesięcy o więcej niż `BILLING_PERIOD_TOLERANCE_DAYS` (7 dni) niczego nie przesądza. Granice z `billingWeekData` wyznacza też zmiana umowy lub grupy taryfowej: u prosumenta (G11 → G12W) granice 2025-12-12 i 2026-01-01 dały 20 dni, czyli po zaokrągleniu fałszywy okres miesięczny. Przy rozliczeniu 6- i 12-miesięcznym półroczne okno portalu zwykle ma najwyżej jedną granicę.
- **Roczne zużycie** — wg taryfy Enea Operator: przedział ustala się z energii zużytej „w okresie jednego roku kończącego się z dniem ostatniego dokonanego odczytu” (pkt 3.1.30); kto zużywa krócej niż rok — z całego zużycia do ostatniego odczytu (pkt 3.1.31); przed pierwszym odczytem — poniżej 500 kWh (pkt 3.1.32). Dzień odczytu: najpóźniejszy z (ostatni początek okresu z `billingWeekData` − 1 dzień; odczyty doliczone od niego co długość okresu, dopóki sięgają statystyki — `billing_cycle`, bo okno portalu kończy się wcześniej niż dziś i zwykle nie pokazuje ostatniego odczytu; encja `bill_last_reading`); bez żadnego — ostatni dzień statystyk (`last_365_days`, szacunek). Encje dat odczytu istnieją tylko przy skonfigurowanym enea_prices, więc przy podpowiedziach do nowego wpisu zostaje portal i cykl. Zużycie = różnica sumy „Energia pobrana” na granicach `(rok wcześniej, dzień odczytu]` (`_async_consumption`, która podaje też pierwszy dzień statystyk — pierwszy z niezerową sumą, bo starsze wersje zerowały dni od montażu do początku danych w portalu). Rok jest pełny, gdy statystyki sięgają jego początku (także sprzed wymiany licznika, jeśli wpis Enea powstał wcześniej), albo dla nowego przyłącza: aktywny licznik zamontowany w tym roku, bez wcześniejszego w `meters[]`, a statystyki zaczynają się razem z nim (`NEW_CONNECTION_STATISTICS_SLACK`) — wtedy suma od początku jest dokładnie tym, czego chce pkt 3.1.31. Brak wyniku, gdy statystyki nie sięgają dnia odczytu albo rok nie jest pełny (wymiana licznika, historia portalu krótsza niż rok) — suma mogłaby tylko zaniżyć przedział. Wyjątek: gdy już ta niepełna suma przekracza 2800 kWh, przedział jest przesądzony — wynik zostaje z `annual_kwh_partial=True` (dolna granica). Energia pobrana także u prosumentów — autokonsumpcji nie widzi ani licznik, ani Operator.
- `capacity_bracket` mapuje zużycie na przedział 0–3 tymi samymi granicami co `MonthlyFees.get_capacity` w enea_prices (`CAPACITY_BRACKET_LIMITS_KWH`).

**Zgłoszenia i naprawa.** Po wyliczeniu instalacji krok statystyk woła `async_update_installation_issues`: dla każdego ustawienia enea_prices, które licznik pokazuje inaczej, powstaje zgłoszenie `phases_mismatch` / `billing_months_mismatch` / `annual_kwh_mismatch` (`is_fixable=True`, `data` = `tariff`, `setting`, `value`); zgodne albo nieprzesądzone (`None`) — kasowane. Roczne zużycie porównywane jest przedziałem (`capacity_bracket`), bo tylko on wpływa na opłatę. Przycisk „Napraw” (`repairs.py`, `ConfirmRepairFlow` z opisem z placeholderów zgłoszenia) zapisuje wartość we wpisie enea_prices dopasowanym jak `find_prices_config` (klucze `ENEA_PRICES_CONF_*` — schemat danych wpisu enea_prices) i przeładowuje go; enea_prices po setupie przeładowuje wpisy Enea swojej grupy, więc zgłoszenie znika przy ich kroku statystyk. Dla rocznego zużycia zapisywane jest zmierzone `round(kWh)`, nie wartość opcji — opłaty liczą się progami, a formularz enea_prices pokazuje opcję przedziału. Gdy grupę taryfową raportuje więcej niż jeden licznik (`_meters_in_tariff`), nic nie jest zgłaszane: dzielą jeden wpis enea_prices, a poprawka dla jednego psułaby drugi. Licznik, który to stwierdzi, kasuje też zgłoszenia instalacji pozostałych liczników grupy — ustawiony wcześniej był jeszcze sam i zdążył je założyć. Zgłoszenia są nietrwałe (`is_persistent=False`), więc numer PPE z placeholderów nie trafia do raportu diagnostycznego — HA dołącza tam tylko id i datę takich zgłoszeń.

### Automatyczne przeładowanie

`manifest.json` ma `after_dependencies: ["enea_prices"]`: przy starcie HA enea_prices (o ile jest zainstalowana) ładuje się pierwsza, więc licznik od razu ją widzi i poniższe przeładowanie — drugie logowanie i pobranie dashboardu przy każdym starcie — nie jest potrzebne. To nie jest zależność: bez enea_prices integracja ładuje się normalnie.

`enea_prices.__init__` po swoim setup wywołuje `_async_reload_matching_enea_entries`, która przeładowuje wpisy Enea z pasującą taryfą. Dzięki temu użytkownik nie musi ręcznie przeładowywać integracji po zainstalowaniu `enea_prices`.

## Dokumentacja API Enea

Baza URL: `https://portalodbiorcy.operator.enea.pl/portalOdbiorcy/api`

Zapisane odpowiedzi API mogą leżeć lokalnie w `data/` — katalog jest celowo w `.gitignore`, bo zawiera prawdziwe dane odbiorcy (numer PPE, `meter_id`, adres). Nie commituj go i nie przepisuj z niego wartości do kodu, testów, dokumentacji, commitów ani PR — w przykładach używaj zmyślonych (np. `meter_id` `12345`, PPE `590310600000001234`).

### Logowanie

```
POST /auth/login
Content-Type: application/json

{"username": "email@example.com", "password": "haslo"}
```

**Odpowiedź sukcesu (200):**
- Header `Set-Cookie: PER_JSESSIONID=<wartość>` — to ciasteczko musi być wysyłane we wszystkich kolejnych żądaniach
- aiohttp zarządza nim automatycznie przez CookieJar sesji

**Błąd autoryzacji (401):** nieprawidłowe dane logowania

### Lista liczników (PPE)

```
GET /user/ppes
Cookie: PER_JSESSIONID=<wartość>
```

Zwraca listę punktów poboru energii przypisanych do konta. Pole `address` jest zawsze `null` — adres dostępny tylko przez endpoint dashboard. Odpowiedź cachowana przez 5 minut (patrz `METERS_CACHE_TTL` w `const.py`).

### Dashboard PPE (główne źródło danych)

```
GET /consumptionDashboard/ppe/{id}
Cookie: PER_JSESSIONID=<wartość>
```

Gdzie `{id}` to pole `id` z odpowiedzi `/user/ppes` (np. `12345`). Główny endpoint odpytywany przez coordinator zgodnie z konfigurowalnym interwałem (domyślnie 3h 30min, zmiana przez options flow).

Kluczowe pola odpowiedzi:
- `address` — pełny adres PPE `{street, houseNum, apartmentNum, postCode, city, district, parcelNum}`
- `agreementPower` — moc umowna (kW)
- `tariffGroupName` — nazwa grupy taryfowej (np. `"G12"`)
- `detailedStatus` — status licznika
- `meters[]` — historia fizycznych liczników `{serialNumber, typeName, assemblyDate, disassemblyDate}`
- `currentValues[]` — aktualne odczyty energii:
  - `measurementId=1` → energia czynna pobrana
  - `measurementId=2` → energia czynna oddana
  - `measurementId=3`–`6` → energia bierna, kwadranty I–IV (`unit.symbol="Varh"`); u części liczników są w `currentValues` (#61), u innych tylko w `billingWeekData`. Integracja ich nie używa — sensory energii powstają wyłącznie dla `MEASUREMENT_ID_CONSUMPTION`/`MEASUREMENT_ID_GENERATION` (`const.py`; numeracja inna niż `MeasurementType` endpointu statystyk)
  - `valueNoZones.value` — suma stref (kWh)
  - `valueZone1.value`, `valueZone2.value`, … — wartości per strefa
  - `ppeZones[]` — nazwy stref np. `["Dzień 1.8.1", "Noc 1.8.2"]`
  - `readingDate` — timestamp ostatniego odczytu (ms)
  - `unit.symbol="Wh"`, `unit.scaler=3` → wartości są w kWh

### Wiadomości (powiadomienia)

```
POST /notification/
Content-Type: application/json
Cookie: PER_JSESSIONID=<wartość>

{"ppes": [12345, -1], "groups": null, "timeRange": 6, "timeStart": "2026-10-10", "timeEnd": "2026-10-11"}
```

Zakładka „Wiadomości” (`#!/ems/powiadomienia`). `ppes` to ID licznika i `-1` — wiadomości do wszystkich odbiorców (np. przerwa techniczna portalu). `timeRange` (`NotificationTimeRange`) odpowiada zakładkom: 1 = doba, 2 = tydzień, 3 = miesiąc, 4 = rok (od `timeStart`), 5 = wszystkie (daty jako napis `"null"`), 6 = własny przedział (`timeStart`–`timeEnd`, oba włącznie). Rok i wszystkie odpowiadają wyraźnie wolniej niż kilka dni.

Odpowiedź to lista wiadomości (znaczenie pól z frontendu `dist/js/app.js` i szablonów `js/app/messages/view/messages-main.html`, `js/app/dashboardPGE/view/message-modal.html`):
- `id` — ID wiadomości (wspólne dla wszystkich odbiorców wiadomości `-1`)
- `title`, `content` — tytuł i treść (frontend wyświetla treść jako tekst, nie HTML)
- `notificationCategory` — kategoria (kolumna „Kategoria”)
- `date` — data otrzymania (ms)
- `ppeCodes` — numery PPE, których dotyczy wiadomość; pusty napis dla wiadomości do wszystkich
- `isRead` — przeczytana; frontend oznacza ją przez `POST /notification/read/{id}` po zamknięciu okna
- `hasFile`, `fileName` — załącznik do pobrania z `GET /notification/attachment/{id}` (wymaga sesji)
- `expiryDate` — data ważności (ms) albo `null`; frontend jej nie używa. W jedynym znanym przykładzie (prace serwisowe 16:30–18:00) wypada o 16:15
- `presentedAfterLogin`, `presentedAfterEveryLogin` — wiadomość wyświetlana w oknie po zalogowaniu; frontend bierze je z `GET /notification/count` (`{count, notificationsAfterLogin}`, `count` = licznik przy kopercie)

`POST /notification/read/{id}` — bez treści (frontend: `$http.post('api/notification/read/' + id)`, bez nagłówków CSRF); odpowiedź nieczytana (potwierdzone 2026-10-11: HTTP 200, 5 B), sukces = 200 albo 204 (`EneaApiClient.mark_notification_read`, `_request(..., post=True, parse=False)`). Integracja wysyła go po zamknięciu powiadomienia w HA.

Nieużywane przez integrację: `GET /notification/count`, `GET /notification/unique/{max}` (ostatnie wiadomości na dashboardzie portalu, `max` = 10), `GET /notification/attachment/{id}`.

### Endpoint statystyk historycznych — single day (legacy)

```
GET /consumption/{ppeId}/1/{date}/{measurementType}/{resolution}
Cookie: PER_JSESSIONID=<wartość>
```

| Parametr | Opis |
|----------|------|
| `ppeId` | ID licznika (pole `id` z `/user/ppes`) |
| `date` | Data w formacie `YYYY-MM-DD` |
| `measurementType` | 1=energia pobrana, 5=energia oddana, 4=moc pobrana, 9=moc oddana |
| `resolution` | 1=15 min (96 wpisów), 2=60 min (24 wpisy) |

### Endpoint statystyk historycznych — zakres dat

```
GET /consumption/{ppeId}/{startDate}/{endDate}/{measurementType}/{resolution}[/{dataSource}]
Cookie: PER_JSESSIONID=<wartość>
```

| Parametr | Opis |
|----------|------|
| `ppeId` | ID licznika (pole `id` z `/user/ppes`) |
| `startDate` | Data początkowa w formacie `YYYY-MM-DD` (włącznie) |
| `endDate` | Data końcowa w formacie `YYYY-MM-DD` (włącznie) |
| `measurementType` | 1=energia pobrana, 5=energia oddana, 4=moc pobrana, 9=moc oddana |
| `resolution` | 2=60 min (zalecane; 24 wpisy × liczba dni) |
| `dataSource` | opcjonalny, tylko licznik prosumenta: 1=przed bilansowaniem (domyślnie), 2=po bilansowaniu (energia, rozdzielczość 60 min lub grubsza) |

Kolejność segmentów wzięta z frontendu Portalu Odbiorcy Enea (`dist/js/app.js`): polyfill `Object.prototype.join` skleja wartości obiektu zapytania (`id, dateFrom, dateTo, measurementId, dayGranulation, dataSourceId`) przez `/`. Dla innych liczników portal nie wysyła szóstego segmentu.

Kluczowe pola odpowiedzi:
- `valuesToTable[]` — płaska lista slotów godzinowych, `timeId` powtarzający się per dzień (godzina doby)
- `values[]` — dla krótkiego zakresu te same sloty co `valuesToTable[]`; dla zakresu obejmującego kilka miesięcy **sumy miesięczne**: jeden wpis na miesiąc, `timeId` = numer miesiąca, dodatkowa pozycja `tarifZoneId: -1` z sumą stref, a `integrationEnd` nie jest końcem tego miesiąca (w zrzucie marzec–październik 2026 przesunięty o dwa miesiące, np. marzec → 31.05 23:59:59). Bieżący, niepełny miesiąc nie ma wpisu. Krótsze zakresy mają sumy drobniejsze: 41 dni (16.09–26.10.2026) — **dzienne** (`timeId` = dzień miesiąca, `integrationEnd` 23:59:59 tego dnia), pół roku (01.05–26.10.2026) — **tygodniowe** (26 wpisów); też z pozycją `tarifZoneId: -1`. Kod bierze **dłuższe** z pól `values`/`valuesToTable`, więc sumy nigdy nie trafiają do statystyk jako godziny
- `valuesToTable[].integrationEnd` — znacznik końca godziny slotu (ms epoki); źródło dokładnego czasu slotu (`slot_start_dt`), odporne na DST — używane zamiast wyliczania z `timeId`
- `items[].tarifZoneId` — ID strefy
- `items[].value` — wartość (kWh lub kW), może być `null` gdy brak odczytu
- `items[].status` — `0` przy `value: null` (także dla strefy, do której godzina nie należy), `1` przy zwykłej wartości, `2` w dniu montażu licznika do godziny montażu włącznie oraz w sumach miesięcznych
- `zones[]` — definicje stref wspólne dla całego zakresu: `{id, name}` (np. `{id: 1, name: "Dzień"}`)
- `valuesWinterToTable[]` / `valuesWinter[]` — puste poza dobą zmiany czasu na zimowy; wtedy druga 02:00–03:00 (zob. „Doba 25 h” w Architekturze statystyk)
- Zwykle 24 sloty na dobę, ale **23 w dniu zmiany czasu na letni** (brak `timeId` 2); podział na doby idzie po `integrationEnd`, nie po stałej liczbie slotów. Doba zmiany na zimowy ma w `valuesToTable` 24 sloty, 25. jest w `valuesWinterToTable`

Wydajność (zmierzona): 6 miesięcy ~2s, rok ~5.5s, 3 lata ~26s (5.5 MB).

Licznik wysyła dane za poprzedni dzień zwykle między północą a 6:00 (obserwacja na OTUS3), więc przy domyślnym interwale 3,5 h trafiają do HA zwykle przed 10:00. Zanim zostaną wysłane, doba ma komplet slotów z `value: null` (`status: 0`).

## Wiadomości z Portalu Odbiorcy Enea

`EneaNotifications` (`notifications.py`) zamienia nowe wiadomości **konta** na powiadomienia HA (`persistent_notification.async_create`). Jeden obiekt na konto, w `EneaAccount` obok wspólnego klienta (`hass.data[DOMAIN][username]`); koordynator dostaje go tylko przy włączonej opcji `notifications` (domyślnie tak). Wołane po kroku statystyk przy każdym odświeżeniu; w trakcie startu HA odraczane razem z nim (`_async_update_after_start`) — pierwsze sprawdzenie pobiera całą historię, co po aktualizacji integracji wydłużałoby start. Błąd (portal, nietypowa odpowiedź) nie psuje odświeżenia: `async_update` go łapie, loguje jako ostrzeżenie i trzyma w `error` (raport diagnostyczny: `notifications.error`; przy wyłączonej opcji `notifications` = `None`).

- **Jedno zapytanie na konto**: `ppes` = ID wszystkich niewyłączonych wpisów konta z włączoną opcją (z `config_entries`, także jeszcze niezaładowanych) + `-1`. Sprawdzenie pod `asyncio.Lock`; drugie w ciągu `NOTIFICATIONS_MIN_INTERVAL` (10 min) dla tych samych liczników jest pomijane — przy starcie i setupie wszystkie liczniki odświeżają się naraz. Nieudane sprawdzenie nie liczy się do odstępu, więc następne odświeżenie próbuje od razu.
- **Pierwsze sprawdzenie** (brak zapisu) albo licznik, o który konto jeszcze nie pytało (`meters` w zapisie), pobiera całą historię (`timeRange` 5) dla wszystkich liczników; **kolejne** — przedział od ostatniego sprawdzonego dnia (włącznie, bo wiadomość mogła przyjść po sprawdzeniu) do dziś (`timeRange` 6). Przerwa w działaniu HA nie gubi wiadomości.
- Powiadomienie dostaje tylko wiadomość widziana **pierwszy raz** i spełniająca `should_show` (portal wciąż by ją pokazał): po `expiryDate` — nigdy; `presentedAfterEveryLogin` — tak, nawet przeczytana (portal pokazuje ją po każdym logowaniu); przeczytana (`isRead`) — nie; nieprzeczytana z `presentedAfterLogin` albo z `expiryDate` w przyszłości — tak; pozostałe — otrzymane najwyżej `NOTIFICATION_MAX_AGE` (30 dni) temu, bo pierwsze pobranie całej historii pokazałoby nieprzeczytane wiadomości sprzed lat. Wszystkie pobrane ID trafiają do widzianych, także te bez powiadomienia. Logowanie integracji (`/auth/login`) nie jest logowaniem we frontendzie — nie pokazuje okien `notificationsAfterLogin` ani nie oznacza niczego jako przeczytane.
- Widziane ID, ostatni sprawdzony dzień, sprawdzane liczniki, **pokazane i niezamknięte** powiadomienia (`shown`: tytuł i tekst) oraz wiadomości do oznaczenia jako przeczytane (`read_to_send`) są w `Store` `.storage/enea.notifications.{skrót}` — skrót SHA-256 loginu po casefold (`storage_key`), bo login to adres e-mail. Usuwany w `async_remove_entry` razem z ostatnim wpisem konta.
- **Powiadomienie wisi do zamknięcia.** HA trzyma powiadomienia tylko w pamięci (`persistent_notification` nie ma `Store`), więc pierwsze `async_update` po starcie (`_async_load`) odtwarza wszystkie z `shown` — bez względu na `expiryDate`.
- **Zamknięcie = przeczytanie.** `EneaNotifications` słucha `persistent_notification.async_register_callback`; `REMOVED` (także „zamknij wszystkie”) dla ID z `shown` przenosi wiadomość do `read_to_send` i w zadaniu wysyła `mark_notification_read`. Odmowa portalu zostawia ID w `read_to_send` — `async_update` wysyła je przed każdym sprawdzeniem. Zatrzymanie HA nie wysyła `REMOVED`, więc restart niczego nie oznacza. Obserwator jest wyrejestrowywany (`unsubscribe`), gdy konto znika z `hass.data` albo dostaje nowego klienta. Wiadomość widziana przez dwa konta HA pokazuje raz, a zamknięcie oznacza ją w obu.
- Przeczytanie wiadomości w portalu nie zamyka powiadomienia w HA — sprawdzenia przyrostowe nie pobierają starszych dni, a pobieranie od najstarszego pokazanego powiadomienia rosłoby z każdym dniem.
- ID powiadomienia: `enea_notification_{id wiadomości}` (`NOTIFICATION_ID`), więc wiadomość do wszystkich odbiorców HA pokazuje raz, także przy licznikach na różnych kontach.
- Tytuł: „Portal Odbiorcy Enea: {title}”. Treść: `content`, pod nią kursywą kategoria · data otrzymania (lokalna) · PPE z `ppeCodes`, a przy załączniku `📎 [fileName](strona Wiadomości)` — dopisane elementy nie zawierają słów, więc nie wymagają tłumaczeń.

## Sensory

### Diagnostyczne (EntityCategory.DIAGNOSTIC)
| Klucz | Źródło danych |
|-------|--------------|
| `tariff` | `tariffGroupName` |
| `capacity` | `agreementPower` |
| `status` | `detailedStatus` |
| `address` | `address` (przez `format_address()`) |
| `reading_date` | `currentValues[0].readingDate` |
| `meter_model` | `meters[].typeName` aktywnego licznika |
| `meter_assembly` | `meters[].assemblyDate` aktywnego licznika (sensor TIMESTAMP); ta sama data zostaje w atrybucie `assembly_date` sensora `meter_model` |
| `phases` | wnioskowane przez `infer_phases` (sensor ENUM) + atrybut `source` |
| `statistics_until` | `coordinator.statistics_until` (sensor DATE, osobna klasa `EneaStatisticsDateSensor`) |
| `han_wmbus` | `wmbusStatus` + `hanAvailable` (sensor ENUM, `_han_port_state`) |
| `han_p1` | `p1Status` + `hanAvailable` (sensor ENUM, `_han_port_state`) |
| `transmission` | `transmissionStatus` (binary_sensor, `CONNECTIVITY`) |
| `han_available` | `hanAvailable` (binary_sensor) |
| `switch_state` | `switchState` (sensor ENUM) + atrybut `load_status` z `drvSwitchLoadStatus` |
| `billing_period_start` | `billingWeekData` (sensor DATE, `billing_period_starts` z `connector.py`) + atrybut `period_starts` |

`han_wmbus`, `han_p1`, `han_available` i `switch_state` mają `entity_registry_enabled_default=False` (niszowe). Żaden kod nie czyta stanów encji diagnostycznych — instalacja, Naprawy, rachunek i podpowiedzi w enea_prices (`runtime_data.coordinator.detected_installation`) biorą dane z koordynatora — więc każdą można wyłączyć bez skutków ubocznych; raport diagnostyczny pokaże wtedy pusty stan.

Liczba faz instalacji (`phases`) nie występuje w żadnym endpoincie Portalu Odbiorcy Enea (sprawdzone: dashboard PPE, `/user/ppes` — tylko `connectionVoltage: "nN"` i `bestMeterCategory: "AMI"`, `/queryParams/measuredValues/ppe/{id}` — pusta lista). `infer_phases` (`connector.py`) wnioskuje ją najpierw z modelu aktywnego licznika (`PHASES_BY_METER_MODEL` w `const.py` — wpisuj tylko modele o pewnej liczbie faz), a gdy model jest nieznany — z mocy umownej `>= PHASES_THREE_MIN_CAPACITY_KW` (12 kW, z zapasem ponad ~9,2 kW przyłącza jednofazowego 40 A) → trójfazowa. Niska moc niczego nie przesądza; wtedy stan nieznany (`None`). Atrybut `source` (`meter_model` / `contractual_capacity`) jest pomijany, gdy stan nieznany. Wynik zasila też zgłoszenia w Naprawach — patrz sekcja „Zgłoszenia w Naprawach (Repairs)”.

Stany portów HAN odwzorowują ikonki Portalu Odbiorcy Enea (`js/app/portHan/view/han-status-icons.html`): `hanAvailable = false` → `not_supported`; `wmbusStatus`/`p1Status` `null`/`0` → `inactive`, `1` → `active`, `2` → `in_progress` (wniosek w realizacji), `3` → `waiting_for_meter`; nieznany kod → stan nieznany. Pole `switchState` to stan członu wykonawczego (przekaźnika zdalnego odłączania zasilania), wyświetlany w Portalu Odbiorcy Enea jako kolorowa ikonka przy statusie PPE: `0` → `off` (czerwona), `1` → `removed` (czarna), `2` → `warning` (pomarańczowa), `3` → `on` (zielona) — kody i kolory pochodzą z klas CSS, znaczenie słowne jest wywnioskowane. `drvSwitchLoadStatus` to tekst z tooltipa tej ikonki (zwykle pusty) — trafia do atrybutu `load_status` tylko gdy niepusty.

### Okresy rozliczeniowe z `billingWeekData` (obserwacja)

`billingWeekData[]` z dashboardu PPE (jeden wpis na `measurementId`, segmenty wspólne dla wszystkich pomiarów) przeplata segmenty dzienne z segmentami obejmującymi cały okres rozliczeniowy. Na jednym przykładzie (faktura „Za okres od 07/06/2026 do 05/08/2026”) potwierdzono, że **początek każdego długiego segmentu (`timeFrom`) to pierwszy dzień okresu na fakturze**:

```
2026-04-07 → 06-02   długi — początek okna danych (dateTo − 6 mies.), NIE granica okresu
2026-06-02 … 06-07   dzienne
2026-06-07 → 08-02   długi — okres od 07.06
2026-08-02 … 08-06   dzienne
2026-08-06 → 10-01   długi — bieżący okres od 06.08 (kończy się na dateFrom, czyli początku bieżącego tygodnia)
```

Wpisy dzienne między długimi segmentami nie mają znaczenia dla granic. `billing_period_starts` zwraca `timeFrom` segmentów trwających co najmniej `BILLING_PERIOD_MIN_SEGMENT` (2 dni — odporne na dobę 25 h przy zmianie czasu), z pominięciem segmentu o indeksie 0 (początek okna). Przy rozliczeniu rocznym półroczne okno może nie zawierać żadnej granicy.

Na razie wynik jest **tylko wyświetlany** w sensorze `billing_period_start` — użytkownik obserwuje, czy granice zgadzają się z kolejnymi fakturami.

**TODO (po potwierdzeniu na kolejnych fakturach):** automatyczne ustawianie encji `bill_prev_reading` / `bill_last_reading` (okres `(d1, d2]`, więc data = początek okresu − 1 dzień; dla przykładu wyżej: d1 = 2026-06-06, d2 = 2026-08-05). Proponowane zachowanie: aktualizować encje dat tylko gdy Portal Odbiorcy Enea pokaże **nową** granicę, żeby ręczna korekta użytkownika nie była nadpisywana przy każdym odświeżeniu.

### Energia (widoczne w dashboardach)
Tworzone dynamicznie w `async_setup_entry` na podstawie `currentValues[]`. Sensory dla wyłączonego kierunku (`fetch_consumption=False` lub `fetch_generation=False` w options) nie są tworzone.
- `consumption_total` / `generation_total` — sumy stref (statyczne)
- `consumption_zone{i}` / `generation_zone{i}` — per strefa (dynamiczne, nazwy z `ppeZones[]` bez kodu OBIS — `zone_name`)
- Atrybut `source` = `statistic_id` statystyki zewnętrznej z tą samą energią (`enea:..._energia_pobrana_dzien`). Panel energii od HA 2026.12 podpowiada każdą encję energii spoza dashboardu („N meters aren't in your energy dashboard yet”), ale pomija encję, której `source` już na nim jest — konwencja pomocników (`utility_meter`); listę odrzuconych frontend trzyma w danych użytkownika, integracja jej nie dotyka. Gdy użytkownik doda statystyki `enea:`, sensory przestają być podpowiadane. Raport diagnostyczny maskuje `source` (`mask_ppe`).

### Szacowanie rachunku (EneaBillSensor + EneaBillDateEntity, opcjonalne)
Tworzone gdy `find_tariff_group` zwraca pasującą taryfę z `enea_prices`.
- Dwie encje `DateEntity` (Platform.DATE, `RestoreEntity`) — „Data poprzedniego odczytu" i „Data ostatniego odczytu". Po zmianie daty wołają `coordinator.async_recompute_bills()`.
- Dwa sensory `EneaBillSensor` (Platform.SENSOR) — „Szacowany rachunek – poprzedni okres" i „Szacowany rachunek – bieżący okres". `device_class=MONETARY`, PLN, **bez `state_class`**. `native_value` z `coordinator.bill_estimates[key].total`.
- `coordinator.bill_estimates` (dict `BILL_KEY_PREVIOUS/CURRENT → BillEstimate | None`) przeliczany przez `async_recompute_bills()` — wywołanie: po zmianie daty, po każdym odświeżeniu gdy daty są ustawione.
- `BillEstimate` z `billing.py`: `kwh_by_zone` (float), `energy_by_zone_netto`, `variable_network_by_zone_netto`, `quality_by_zone_netto`, `oze_by_zone_netto`, `cogeneration_by_zone_netto`, `capacity_by_zone_netto` (grupy C), `trade_fee_netto`, `energy_netto`, `distribution_netto`, `fixed_network_netto`, `fixed_transition_netto`, `fixed_capacity_netto`, `fixed_subscription_netto`, `distribution_months`, `total_netto`, `total` (jedyne brutto = stan sensora), `months`, `start`, `end`, a przy opustach `returned_kwh_by_zone`, `billed_kwh_by_zone`, `net_metering_left_kwh` (bez opustów puste / `None`), `unpriced_kwh` (0 gdy wszystko wycenione). Atrybuty sensora (w kolejności faktury): `start`, `end`, `months`, `distribution_months` → `kwh_{strefa}`, (opusty: `returned_kwh_{strefa}`, `billed_kwh_{strefa}`), `energy_{strefa}_netto` per strefa → `trade_fee_netto` → (opusty: `net_metering_left_kwh`) → (`unpriced_kwh`, gdy > 0) → `energy_netto` → `fixed_network_netto`, `fixed_transition_netto`, `fixed_capacity_netto` → `variable_network_{strefa}_netto`, `quality_{strefa}_netto`, `oze_{strefa}_netto`, `cogeneration_{strefa}_netto` per strefa → `fixed_subscription_netto` → `distribution_netto` → `total_netto`.

## Zgłoszenia w Naprawach (Repairs)

`issues.py` — `async_update_issues(hass, entry_id, meter_code, data)` wołane na końcu każdego `_async_update_data` (nieznany model) i `async_update_installation_issues(...)` wołane w kroku statystyk po wyliczeniu instalacji (zgłoszenia instalacji, zob. „Instalacja wykryta z licznika”); każde zgłoszenie jest tworzone, dopóki warunek zachodzi, i usuwane, gdy przestaje (`ir.async_delete_issue`). ID zgłoszeń: `{klucz}_{entry_id}` (ID zgłoszeń trafiają do raportu diagnostycznego, więc nie mogą zawierać PPE ani `meter_id`; koordynator dostaje `config_entry` w konstruktorze), klucze `ISSUE_*` w `const.py`, teksty w sekcji `issues` tłumaczeń. `async_remove_entry` w `__init__.py` usuwa zgłoszenia licznika przy usunięciu wpisu.

| Klucz | Warunek | Uwagi |
|-------|---------|-------|
| `phases_mismatch` | `detected_installation.phases` znane, `find_prices_config` zwraca konfigurację i `phases != cfg.phases`; pomijane, gdy `cfg.contract_power` (C11: wpis trzyma moc umowną zamiast faz) | Naprawialne (`repairs.py`); poprawka ustawienia w enea_prices przeładowuje wpisy Enea → zgłoszenie znika przy ich kroku statystyk |
| `billing_months_mismatch` | `detected_installation.billing_months` znane i różne od `cfg.billing_months` | Naprawialne, jak wyżej |
| `annual_kwh_mismatch` | `detected_installation.annual_kwh` znane i `capacity_bracket` inny niż dla `cfg.annual_kwh`; pomijane dla `cfg.contract_power` (mocowa od kWh, nie ryczałt) | Naprawialne; zapisuje zmierzone `round(kWh)` |
| `prices_not_configured` | enea_prices jest wśród integracji niestandardowych HA (`async_get_custom_components`), jej `TARIFFS` zawiera grupę licznika (casefold) i nie ma wpisu enea_prices tej grupy (`find_prices_entry` — także niezaładowany) | Naprawialne: `PricesSetupRepairFlow` startuje config flow enea_prices (`source=user`) i zwraca `next_flow`, a formularz wypełnia się z licznika. W kroku statystyk (po starcie HA), żeby nie mignęło przy każdym restarcie, zanim enea_prices się załaduje. Bez zainstalowanej enea_prices nic — Naprawy to nie miejsce na reklamę. `TARIFFS` czytane jak `AKCYZA`: import pakietu (`integration.async_get_component()`), potem `sys.modules[f"{pkg_path}.tariffs"]` |
| `unknown_meter_model` | model aktywnego licznika nie występuje w `PHASES_BY_METER_MODEL` | `learn_more_url` i placeholder `report_url` otwierają formularz `.github/ISSUE_TEMPLATE/new_meter_model_{pl,en}.yml` (`ISSUE_TEMPLATE_NEW_METER_MODEL`; wersja wg `hass.config.language`) z wypełnionymi przez query string polami `model` i `capacity` (id pól formularza) — nigdy PPE/adres. Po zgłoszeniu dopisz model do `PHASES_BY_METER_MODEL`. Zmiana `id` pól w formularzach wymaga zmiany w `_new_meter_model_url` |

Wszystkie mają `IssueSeverity.WARNING` — użytkownik może je zignorować w UI. `unknown_meter_model` ma `is_fixable=False`; trzy zgłoszenia instalacji są naprawialne i nie powstają, gdy tę samą grupę taryfową raportuje więcej niż jeden licznik.

## Statystyki aktualne do

`coordinator.statistics_until` — lokalna data najnowszej godziny we wszystkich aktywnych seriach energii/mocy (`_async_latest_statistics_date`, to samo zapytanie co na początku `_async_fetch_and_inject_stats`). Odświeżana w każdym `_async_update_data` po `async_block_till_done()` recordera, żeby uwzględnić dni wstrzyknięte w tym samym cyklu; dni z backfillu w tle pojawią się w kolejnym odświeżeniu.

## Obsługa sesji

- aiohttp `CookieJar` zarządza ciasteczkiem `PER_JSESSIONID` automatycznie
- Przy odpowiedzi 401/403 `_request()` w connectorze ponawia logowanie i powtarza żądanie (z `asyncio.Lock` — zapobiega wielokrotnym re-auth przy równoległych żądaniach)
- Przy restarcie HA sesja jest tracona — `get_meters()` automatycznie wywołuje `authenticate()`
- Przy permanentnym błędzie auth coordinator rzuca `ConfigEntryAuthFailed` → przepływ reauth w UI
- Zmiana danych logowania przez użytkownika: dostępna przez **reconfigure flow** (menu ⋮ integracji) — inaczej niż reauth, który jest wyzwalany automatycznie przez 401
- Reauth i reconfigure sprawdzają, czy konto ma licznik wpisu (`get_meters`, błąd `meter_not_on_account`), i zapisują nowe dane logowania **we wszystkich wpisach tego konta**, których liczniki nowe konto widzi (z `meter_id` z nowego konta), po czym je przeładowują i zamykają ich przepływy reauth. Wpis ze starym hasłem oddawałby je wspólnemu klientowi przy każdym swoim setupie (`update_credentials`).
- Wiele liczników na jednym koncie: współdzielony `EneaAccount` (`EneaApiClient` i `EneaNotifications`) w `hass.data[DOMAIN][username]`. Konto pamięta swoje wpisy (`entry_ids`, także te, których setup się nie udał — zostawiają konto na ponowną próbę); `_async_release_account` szuka konta po `entry_id`, nie po loginie, bo przy unload wpisu ze zmienionym loginem `entry.data` wskazuje już nowy.
- **Sesję zamyka konto, nie HA**: `async_create_clientsession(hass, auto_cleanup=False)`. Sesja z `auto_cleanup` jest zamykana razem z wpisem, w którego setupie powstała — pozostałe liczniki konta zostawały z martwym klientem po pierwszym przeładowaniu tego wpisu albo nieudanym jego setupie. Konto zamyka sesję, gdy znika jego ostatni wpis (`EneaAccount.async_close`), a przy zatrzymaniu HA odpina ją nasłuch `EVENT_HOMEASSISTANT_CLOSE`.
- Każde żądanie ma limit `REQUEST_TIMEOUT_SECONDS` (łącznie z odczytem treści); przekroczenie i zerwane połączenie w trakcie treści to `EneaApiError`.

## Statystyki a sensory — podział odpowiedzialności

| Encja | Źródło danych | Gdzie używana |
|-------|---------------|---------------|
| `sensor.enea_*_energia_pobrana` | `/ppe/{id}` dashboard | Energy Dashboard (encje) |
| `enea:..._energia_pobrana` | `/consumption/...` | Energy Dashboard (statystyki zewnętrzne) |
| `enea:..._koszt_energii_pobrana_dzien` | obliczone z energii + cennik enea_prices | Energy Dashboard (encja śledząca koszty) |
| `sensor.enea_*_szacowany_rachunek_*` | `coordinator.bill_estimates` | podgląd kwoty rachunku w Lovelace |

W Energy Dashboard **nie** dodajemy sensorów energii (`sensor.enea_..._energia_...`) do wykresu historii — zamiast tego dodajemy statystyki zewnętrzne (`enea:...`). Jako „encję śledzącą całkowite koszty" w Energy Dashboard wskazujemy **statystykę zewnętrzną** `enea:..._koszt_...` (widoczną na liście po jednostce PLN), nie encję.

## Opcje integracji (options flow)

Dostępne przez **Ustawienia → Urządzenia i usługi → Enea → Konfiguruj**:

| Opcja | Domyślnie | Opis |
|-------|-----------|------|
| `update_interval` | 3h 30min | Interwał odpytywania dashboardu; minimum 30 min |
| `fetch_consumption` | `True` | Pobieranie statystyk i sensorów energii pobranej |
| `fetch_generation` | `True` | Pobieranie statystyk i sensorów energii oddanej |
| `fetch_power_consumption` | `False` | Pobieranie statystyk mocy pobranej (kW) |
| `fetch_power_generation` | `False` | Pobieranie statystyk mocy oddanej (kW) |
| `notifications` | `True` | Wiadomości z Portalu Odbiorcy Enea jako powiadomienia HA; liczniki konta z włączoną opcją pytają wspólnie (zob. „Wiadomości z Portalu Odbiorcy Enea”) |
| `net_metering` | `none` | System opustów prosumenta: `none` / `0_8` / `0_7` (`NET_METERING_RATIOS`). Pole tylko dla licznika prosumenta (`coordinator.prosumer`; w kroku `configure` — `type` z `/user/ppes`; zostaje edytowalne, gdy już ustawione). Koordynator stosuje je tylko dla prosumenta (`_net_metering`) |

Zmiana opcji powoduje natychmiastowy reload integracji (`EneaOptionsFlow` dziedziczy po `OptionsFlowWithReload`). Integracja nie ma update listenera — przeładowywałby wpis także przy zapisie `entry.data` przez koordynator (`CONF_BALANCED_HISTORY`).

## Akcje (services)

Akcje rejestruje `async_setup` (raz, na cały czas działania integracji), nie wpis — wywołanie bez załadowanego licznika nic nie robi zamiast kończyć się „action not found”. Mają schematy (`SERVICE_*_SCHEMA`: daty przez `cv.date`, `days_back` 1–`BACKFILL_MAX_DAYS_BACK`); data końcowa przed początkową to `ServiceValidationError` (`end_before_start`, sekcja `exceptions` tłumaczeń). Docierają tylko do wpisów w stanie `LOADED`. W `__init__.py` nie importuj nazwy `date` z `datetime` — przesłania podmoduł platformy `date` (pilnuje tego `tests/test_platform_rules.py`).

### `enea.refresh`
Wymusza natychmiastowe pobranie danych dashboardu i uzupełnienie brakujących statystyk (od ostatniej zapisanej daty do wczoraj).

### `enea.backfill`
Importuje statystyki historyczne dla dowolnego zakresu dat. Nie aktualizuje stanów sensorów. Koszty zakresu zapisuje od nowa z `rewrite=True` (zob. „Zmiana cen dni już policzonych”), więc poprawia też koszty policzone przed powstaniem skrótów cen.

| Parametr | Wymagany | Opis |
|----------|----------|------|
| `device_id` | nie | Konkretny licznik; puste = wszystkie |
| `start_date` | nie | Pierwsza data (YYYY-MM-DD); ma pierwszeństwo nad `days_back` |
| `end_date` | nie | Ostatnia data; domyślnie wczoraj gdy podano `start_date` |
| `days_back` | nie | Liczba dni wstecz od wczoraj (1–365) |
| *(brak parametrów)* | — | Domyślnie: ostatnie 30 dni |

## Jak dodać nowe endpointy API

1. **`const.py`** — dodaj URL
2. **`connector.py`** — dodaj metodę wywołującą `await self._request(url, "label")`
3. **`coordinator.py`** — rozszerz `_async_update_data()` o nowe wywołanie; gdy dane urosną, zamień typ generyczny `dict` na własny dataclass
4. **`sensor.py`** — dodaj nowe opisy sensorów w `SENSOR_DESCRIPTIONS` lub nową klasę sensorów

## Zarządzanie wersjami

Przy zmianie struktury danych w `ConfigEntry` (klucze w `entry.data`):
1. Zwiększ `VERSION` w `EneaConfigFlow`
2. Dodaj `async_migrate_entry()` w `__init__.py`

## Wydawanie nowej wersji

1. Podbij `version` w `custom_components/enea/manifest.json` oraz `version` w `pyproject.toml`
2. Podbij przykładową wersję w polu `integration_version` (`placeholder`) w `.github/ISSUE_TEMPLATE/bug_report_pl.yml` i `bug_report_en.yml`
3. Zacommituj: `git commit -m "Release vX.Y.Z"`
4. Wypchnij: `git push`
5. Utwórz release przez GitHub CLI:
   ```
   gh release create vX.Y.Z --title "vX.Y.Z" --generate-notes
   ```
   Flaga `--generate-notes` automatycznie generuje changelog z commitów od poprzedniego tagu.
6. Workflow `release.yaml` dołącza do wydania `enea.zip` (zawartość `custom_components/enea/`). Marketplace (przed HA 2026.11 HACS) instaluje z niego integrację (`zip_release` w `hacs.json`) i liczy jego pobrania. Workflow kończy się błędem, gdy `version` w `manifest.json` nie odpowiada tagowi — wtedy popraw wersję i uruchom go ręcznie (`gh workflow run release.yaml -f tag=vX.Y.Z`).

## Testy na prawdziwych danych

`tests/fixtures/portal/` zawiera zanonimizowane odpowiedzi Portalu Odbiorcy Enea z prawdziwego konta (G12, OTUS3 zamontowany 2026-03-20 12:12, wcześniej MT174 bez danych AMI). Powstają skryptem `scripts/anonymize_fixtures.py` z surowych zrzutów w `data/` (gitignored; nazwy plików jak ścieżka żądania, np. `consumption_id_2026-03-27_2026-04-02_1_2.json`):

- identyfikatory (ID licznika, PPE, adres, numery seryjne, ID i numery umów) zastępowane zmyślonymi (`12345`, `590310600000001234`); skrypt odmawia zapisu, gdy którykolwiek oryginalny identyfikator zostałby w wyniku,
- w wiadomościach (`notification.json` → `notifications.json`) numery PPE konta w `ppeCodes` zastępowane zmyślonym; ID licznika jest tylko w treści żądania, nie w odpowiedzi,
- każda wartość energii i mocy (`value`, `consumption`, `consumptionForReport`, `sumConsumption`) mnożona przez `SCALE` (0,83) — repo jest publiczne i należy do właściciela konta, więc profil zużycia byłby mu przypisywalny; kształt danych (luki, `null`, zera, strefy, doby DST) zostaje.

**Pełny setup w działającym HA** (`tests/ha_instance.py`, testy `test_setup_entry.py` i `test_setup_with_prices.py`): prawdziwy `HomeAssistant` zbudowany jak w bootstrapie (`bootstrap.async_load_base_functionality`: rejestry, wpisy konfiguracji, tłumaczenia), bez pakietu testowego HA. Podmienione są tylko trzy rzeczy:

- sieć — `FakePortal` odpowiada z fixture'ów i zapisuje żądania (wiadomości: `notifications`, filtrowane po dacie otrzymania, `fail_notifications_with`; `mark_notification_read` ustawia `isRead`, `fail_read_with`),
- recorder — `StatisticsDatabase` trzyma statystyki w pamięci per `statistic_id` i obsługuje `get_last_statistics`, `statistics_during_period` (z `change`), `get_metadata`, `async_add_external_statistics`; recorder jest tylko oznaczony jako załadowany,
- zegar — `Clock` (`dt_util.now`), przesuwany między odświeżeniami.

`tests/fake_integrations/custom_components/enea_prices` to mała, prawdziwa integracja-zastępnik (fixture `enea_prices_installed` dokłada ją do `sys.path`, więc loader HA ją znajduje): `tariffs.TARIFFS`, `const.AKCYZA` (reeksport z `tariffs`, importowany w `__init__` jak w oryginale), config flow z czterema ustawieniami i przeładowanie wpisów Enea swojej grupy po setupie — do testów `prices_not_configured`, przycisku „Napraw” z prawdziwym przeładowaniem i akcyzy. Prostsze testy: `make_prices_entry` + `register_prices_entry` udają wpis enea_prices dla G12 (`FakeG12Tariff`: noc 22–6 i 13–15 jak w Portalu Odbiorcy Enea). Fixture'y `clock`, `portal`, `database`, `hass` importuje się z `ha_instance` do modułu testów.

**Klient HTTP** (`tests/test_portal_http.py`): lokalny serwer aiohttp z tymi samymi ścieżkami co Portal Odbiorcy Enea, logowaniem i sesją w ciasteczku `PER_JSESSIONID` (wygasa na żądanie), stroną przerwy technicznej (HTML z kodem 200) i odpowiedziami z fixture'ów. Adresy `URL_*` w `connector.py` są na czas testu przestawiane na serwer.

**Kontrakt z prawdziwą enea_prices** (`tests/test_enea_prices_contract.py`): integracje czytają się nawzajem po nazwach (atrybuty, klucze `entry.data`, moduły), więc testy na zastępnikach zostałyby zielone po zmianie nazwy w enea_prices. Fixture `real_enea_prices` ładuje jej kod z checkoutu `home-assistant-enea-prices` (`ENEA_PRICES_PATH` albo katalog obok tego repo; bez checkoutu testy są pomijane, a ustawiona, ale błędna `ENEA_PRICES_PATH` je oblewa). CI pobiera repo drugim `actions/checkout` (`enea-prices/`). Sprawdzane: klucze wpisu i domeny, `AKCYZA` w `const`, aliasy grup, kształt każdej grupy (okresy, strefy w `COST_ZONE_DISPLAY`, opłaty), każda godzina w wycenianej strefie, `total_brutto` == `_kwh_price` po zaokrągleniu, harmonogram G12 zgodny ze strefami z Portalu Odbiorcy Enea (fixture), a na działającym HA: wpis znaleziony przez `find_prices_config`, przeładowanie licznika po setupie enea_prices, koszty z cen dnia, podpowiedzi `meter_hints` z koordynatora, `prices_not_configured` i naprawa liczby faz z prawdziwym przeładowaniem. Zmieniając coś, co czyta druga integracja, uruchom te testy z jej checkoutem. Wymaga `holidays` (grupa `dev`).

Nowy zrzut: zapisz odpowiedź w `data/`, uruchom `uv run python scripts/anonymize_fixtures.py` i dopisz test w `tests/test_real_data.py`. Doba 25 h: `range_2026-10-19_2026-10-26_1` (tydzień) i `range_2026-10-25_2026-10-25_1` (sam dzień, jak przy codziennym uzupełnianiu) i `range_2026-09-16_2026-10-26_1` (sześć tygodni z sumami dziennymi w `values`). W zakresach z sumami w `values` (sprawdzone też na półrocznym 01.05–26.10, nie w repo — za duży) `valuesWinter` jest puste, a powtórzona godzina jest w `valuesWinterToTable`, tak samo jak w krótkich.

## CI/CD

- `tests.yaml` — pytest z pokryciem oraz `ruff check` (reguły w `[tool.ruff]` w `pyproject.toml`; `ruff format` nieużywany). Importy fixture'ów pytest oznaczaj `# noqa: F401`, bo `ruff check --fix` je usuwa
- `hacs.yaml` — walidacja przez `hacs/action@main` (push, PR, codziennie)
- `hassfest.yaml` — walidacja `manifest.json` przez `home-assistant/actions/hassfest@master`
- `release.yaml` — po opublikowaniu wydania dołącza do niego `enea.zip` dla Marketplace

## Testowanie lokalne

1. Skopiuj `custom_components/enea/` do `<ha_config>/custom_components/enea/`
2. Uruchom ponownie HA
3. Dodaj integrację przez UI: **Ustawienia → Urządzenia i usługi → Dodaj integrację → Enea Licznik**
4. Sprawdź logi: `Ustawienia → System → Logi`, filtruj po `enea`
