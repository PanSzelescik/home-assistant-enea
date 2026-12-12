# AGENTS.md — Enea Licznik Integration

Custom component Home Assistant (domena `enea`) integrujący liczniki zdalnego odczytu (AMI) Enea Operator
przez nieoficjalne REST API Portalu Odbiorcy Enea: sensory z dashboardu PPE, godzinowe statystyki zewnętrzne
energii i mocy, a z zainstalowaną `enea_prices` (`C:\Git\home-assistant-enea-prices`) — koszty i szacowany rachunek.

## Skille — załaduj przed zmianą w danym obszarze

| Zmieniasz | Skill |
|---|---|
| `connector.py`, `parsing.py`, sesja, nowy endpoint, pola odpowiedzi portalu | `api-portalu` |
| zrzuty i fixture'y portalu, `scripts/anonymize_fixtures.py`, `test_real_data.py` | `zrzut-portalu` |
| krok statystyk koordynatora, `statistics.py`, backfill, `assemblyDate`, akcje `refresh`/`backfill` | `statystyki-energii` |
| `costs.py`, przeliczanie kosztów, cokolwiek czytane z `enea_prices` | `koszty` |
| `billing.py`, sensory i daty rachunku | `rachunek` |
| `installation.py`, `issues.py`, `repairs.py`, liczba faz | `instalacja-z-licznika` |
| `notifications.py` | `wiadomosci-portalu` |
| wydanie wersji | `wydanie-wersji` |

## Konwencje ogólne

- Wszystkie stałe konfiguracyjne i behawioralne trzymaj w **`const.py`** — nie definiuj stałych modułowych w innych plikach, jeśli mają szerszy kontekst. Kolejność sekcji: **Integration identity** (`DOMAIN`, `PLATFORMS`, `DEFAULT_NAME`) → **API URLs** (`BASE_URL`, `URL_*`) → **Config entry keys** (`CONF_*`) → **Defaults** (`DEFAULT_*`) → **Statistics API** (`MEASUREMENT_ID_*`, `MeasurementType`, `Resolution`, `DataSource`, `PPE_TYPE_PROSUMER`, `BACKFILL_*`, `RANGE_FETCH_CHUNK_DAYS`).
- Każda nowa funkcja, metoda i klasa musi mieć **docstring**.
- **„Teraz” i „dziś” wyłącznie z zegara HA:** `dt_util.now()` / `dt_util.now().date()`, nigdy `date.today()`, `datetime.now()`, `datetime.today()` ani `datetime.utcnow()`. HA trzyma swoją strefę w `dt_util` i nie ustawia strefy procesu — instalacja Container/Core bez `TZ` działa w UTC, więc przez pierwsze godziny po polskiej północy zegar procesu wskazuje wczoraj. Ta sama zasada obowiązuje w enea_prices, żeby obie integracje widziały ten sam dzień; pilnuje jej `tests/test_clock.py` (AST) w obu repo. Do pomiaru odstępów czasu wolno `time.monotonic()`.
- **Stan encji koordynatora przypisuj do pól `_attr_*`, nie licz go we właściwości z `@cached_property`.** HA unieważnia buforowane właściwości encji (`native_value`, `is_on`, `extra_state_attributes`, …) tylko przy przypisaniu odpowiadającego pola `_attr_*`, a `CoordinatorEntity._handle_coordinator_update()` jedynie wywołuje `async_write_ha_state()` — `@cached_property` zostawia pierwszą wartość aż do restartu. Wzorzec: `_update_attrs()` liczy stan z `coordinator.data` i przypisuje `_attr_*`; woła ją `__init__` oraz nadpisane `_handle_coordinator_update()` (przed `super()`). Zwykłe `@property` też działa (np. `EneaBillSensor`), ale Pyright zgłasza `reportIncompatibleVariableOverride`.
- **Logi i raport diagnostyczny trafiają do publicznych zgłoszeń na GitHubie** (czytać je może także Enea). Nigdy nie loguj pełnego numeru PPE ani wewnętrznego ID licznika (`meter_id`): numer PPE i `statistic_id` przepuszczaj przez `mask_ppe()` (`connector.py`, skraca do `…1234`), a `meter_id` pomijaj. `meter_id` siedzi w URL-ach żądań, a niektóre wyjątki aiohttp (`ContentTypeError`, `TooManyRedirects`, `InvalidURL`) cytują pełny URL — tekst takiego wyjątku przepuszczaj przez `hide_meter_id()` i nie łańcuchuj go (`from None`), bo traceback z `exc_info` przywróciłby URL. `mask_ppe()` tego nie wyłapie (`meter_id` ma mniej niż 10 cyfr). Nowe pola identyfikujące odbiorcę dopisuj do `TO_REDACT` w `diagnostics.py`. ID zgłoszeń w Naprawach buduj z `entry_id`, nie z PPE ani `meter_id`.
- **Nie loguj wyjątków z `exc_info=True`** — traceback idzie wtedy do logu bez maskowania, a błąd rekordera cytuje `statistic_id` (numer PPE). Loguj `masked_traceback(err)` (`connector.py`): pełny traceback z `mask_ppe` i `hide_meter_id`. Ruff zgłasza wtedy BLE001 przy `except Exception` — oznacz `# noqa: BLE001`.
- **Prawdziwe dane odbiorcy** (`data/`, gitignored) nigdy nie trafiają do kodu, testów, dokumentacji, commitów ani PR — w przykładach zmyślone `meter_id` `12345`, PPE `590310600000001234`.
- **Platformy deklarują `PARALLEL_UPDATES = 0`**, a encje spoza koordynatora (`EneaBillDateEntity`) mają `_attr_should_poll = False` — domyślnie HA odpytywałby je co 30 s.
- **Nie twórz metod będących wyłącznie wrapperami** — jeśli metoda X robi tylko `return await self.Y()`, spłaszcz X i Y w jedną metodę. Wyjątek: gdy HA wymusza nazwę metody jako punkt wejścia (np. `async_step_reauth` z `entry_data`), użyj rozróżnienia po zawartości parametru zamiast osobnej metody `_confirm`.
- **README jest dla użytkownika**: po polsku, zwięźle — co integracja daje i co ma zrobić użytkownik. Szczegóły działania trafiają do `AGENTS.md` i skilli, instrukcje dla współtwórców (testy, pokrycie) do `CONTRIBUTING.md`. Sekcja instalacji jest między znacznikami `<!-- ha-marketplace:exclude-start/end -->` — Marketplace ma własny przycisk instalacji.
- Zawsze **„Portal Odbiorcy Enea”** (z wielkiej litery) — nigdy „portal Enea” ani „portal” — w UI, tłumaczeniach, komentarzach i dokumentacji. Po angielsku też „Portal Odbiorcy Enea” (nazwa własna), np. „from the Portal Odbiorcy Enea”.
- Zmiana struktury `entry.data`: zwiększ `VERSION` w `EneaConfigFlow` i dodaj `async_migrate_entry()` w `__init__.py`.

## Struktura projektu

```
custom_components/enea/
├── __init__.py      — setup/unload, EneaAccount (wspólny klient i wiadomości konta w hass.data[DOMAIN][username]), akcje refresh/backfill
├── connector.py     — klient HTTP (EneaApiClient, _request), wyjątki, infer_phases, agreement_tariffs, tariff_group_name, mask_ppe, hide_meter_id, masked_traceback
├── coordinator.py   — EneaUpdateCoordinator: dane sensorów, krok statystyk (pobieranie, wstrzykiwanie, backfill, przeliczanie kosztów), wiadomości, diagnostics_state()
├── parsing.py       — czyste funkcje bez zegara, sieci i HA: odpowiedzi zakresowe → doby do importu (DST, montaż, zerowanie)
├── statistics.py    — statystyki zewnętrzne energii/mocy, write_cumulative_series + _shift_later_totals
├── costs.py         — wycena godzin, statystyki kosztów, skróty cen, TariffHistory, find_tariff_group
├── billing.py       — szacowany rachunek (PricesConfig, BillEstimate)
├── installation.py  — fazy, okres rozliczeniowy, roczne zużycie wyliczone z licznika
├── issues.py / repairs.py — zgłoszenia w Naprawach i ich naprawa we wpisie enea_prices
├── notifications.py — wiadomości konta z portalu → powiadomienia HA
├── config_flow.py   — user, select_meter, configure, reconfigure, reauth; EneaOptionsFlow (OptionsFlowWithReload, bez update listenera)
├── sensor.py / binary_sensor.py / date.py — encje (SENSOR_DESCRIPTIONS, BINARY_SENSOR_DESCRIPTIONS, EneaBillDateEntity)
├── diagnostics.py   — raport diagnostyczny (TO_REDACT, _redact_meter_data, encje kluczowane kluczem, nie entity_id)
├── const.py, services.yaml, manifest.json, translations/{en,pl}.json
```

**Podział źródeł danych:** `/consumptionDashboard/ppe/{id}` → wyłącznie sensory; `/consumption/{id}/...` → wyłącznie
statystyki. W Energy Dashboard używa się statystyk zewnętrznych `enea:...` (energia i koszty), nie encji.

Niezmienniki, które łatwo złamać (szczegóły w skillach):
- Statystyki energii **i kosztów** to statystyki zewnętrzne (`async_add_external_statistics`), nigdy `async_import_statistics` — rekorder kompilowałby je sam i konflikt `UNIQUE` blokowałby statystyki wszystkich encji.
- Krok statystyk podczas startu HA jest odraczany (`async_at_started`); w setupie nie wolno czekać na zapis rekordera.
- Jeden zapis statystyk naraz (`_statistics_lock`); sumy zaczepia się o wpis sprzed zakresu, późniejsze przesuwa `_shift_later_totals`.
- Czas slotu z `integrationEnd`, nie z `timeId`; godziny porównuj po `.timestamp()` (doba 25 h).
- Encje diagnostyczne niczego nie zasilają — kod czyta dane z koordynatora, więc każdą można wyłączyć.

## Kontrakt z enea_prices

Integracje czytają się nawzajem po nazwach, bez importu (duck typing): `enea` czyta wpisy enea_prices
(`entry.data["tariff"]`, `runtime_data.tariff/phases/billing_months/annual_kwh/contract_power/akcyza`,
`const.AKCYZA` i `tariffs.TARIFFS` przez `sys.modules`), a enea_prices czyta `runtime_data.coordinator`
(`tariff_name`, `detected_installation`, `prosumer`). `manifest.json` ma `after_dependencies: ["enea_prices"]`.
Zmieniając coś, co czyta druga integracja, uruchom testy kontraktu z jej checkoutem.

## Testy

- `uv run --locked pytest -q` i `uv run --locked --group dev ruff check .` (reguły w `[tool.ruff]`; `ruff format` nieużywany). Importy fixture'ów pytest oznaczaj `# noqa: F401`, bo `ruff check --fix` je usuwa.
- **Pełny setup w działającym HA** (`tests/ha_instance.py`, `test_setup_entry.py`, `test_setup_with_prices.py`): prawdziwy `HomeAssistant` zbudowany jak w bootstrapie, bez pakietu testowego HA. Podmienione tylko: sieć (`FakePortal` z fixture'ów), recorder (`StatisticsDatabase` w pamięci: `get_last_statistics`, `statistics_during_period` z `change`, `get_metadata`, `async_add_external_statistics`) i zegar (`Clock`, przesuwany między odświeżeniami). Fixture'y `clock`, `portal`, `database`, `hass` importuje się z `ha_instance`.
- `tests/fake_integrations/custom_components/enea_prices` — mała, prawdziwa integracja-zastępnik (fixture `enea_prices_installed`): `TARIFFS`, `const.AKCYZA`, config flow z czterema ustawieniami, przeładowanie wpisów Enea. Prostsze testy: `make_prices_entry` + `register_prices_entry` (`FakeG12Tariff`: noc 22–6 i 13–15 jak w portalu).
- **Kontrakt z prawdziwą enea_prices** (`tests/test_enea_prices_contract.py`): fixture `real_enea_prices` ładuje jej kod z checkoutu (`ENEA_PRICES_PATH` albo katalog obok; bez checkoutu pomijane, błędna ścieżka oblewa; CI pobiera repo drugim `actions/checkout` do `enea-prices/`). Wymaga `holidays` (grupa `dev`).
- CI: `tests.yaml` (pytest z pokryciem + ruff), `hacs.yaml`, `hassfest.yaml`, `release.yaml` (zip dla Marketplace).
