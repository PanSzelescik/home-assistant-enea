---
name: api-portalu
description: Nieoficjalne REST API Portalu Odbiorcy Enea — logowanie i sesja, /user/ppes, dashboard PPE, endpoint statystyk (single day i zakres, dataSource prosumenta, doba 23/25 h), wiadomości. Użyj przy zmianie connector.py, parsing.py, obsługi sesji albo dodawaniu nowego endpointu.
---

# API Portalu Odbiorcy Enea

Baza URL: `https://portalodbiorcy.operator.enea.pl/portalOdbiorcy/api`

Zapisane odpowiedzi API mogą leżeć lokalnie w `data/` — katalog jest celowo w `.gitignore`, bo zawiera prawdziwe dane odbiorcy (numer PPE, `meter_id`, adres). Nie commituj go i nie przepisuj z niego wartości do kodu, testów, dokumentacji, commitów ani PR — w przykładach używaj zmyślonych (np. `meter_id` `12345`, PPE `590310600000001234`). Nowy zrzut do testów — skill `zrzut-portalu`.

**Kluczowa zasada podziału źródeł danych:**
- `/consumptionDashboard/ppe/{id}` → **wyłącznie sensory** (aktualne odczyty, info o liczniku)
- `/consumption/{id}/...` → **wyłącznie statystyki** (dane historyczne godzinowe, resolution=2)

## Logowanie

```
POST /auth/login
Content-Type: application/json

{"username": "email@example.com", "password": "haslo"}
```

Sukces (200): header `Set-Cookie: PER_JSESSIONID=<wartość>` — aiohttp zarządza nim przez CookieJar sesji.
Błąd autoryzacji (401): nieprawidłowe dane logowania.

## Lista liczników (PPE)

`GET /user/ppes` — punkty poboru energii konta. Pole `address` jest zawsze `null` — adres tylko z dashboardu. Odpowiedź cachowana 5 minut (`METERS_CACHE_TTL`).

## Dashboard PPE (główne źródło danych)

`GET /consumptionDashboard/ppe/{id}` — `{id}` to pole `id` z `/user/ppes` (np. `12345`). Odpytywany przez coordinator zgodnie z interwałem (domyślnie 3h 30min, options flow).

Kluczowe pola:
- `address` — `{street, houseNum, apartmentNum, postCode, city, district, parcelNum}`
- `agreementPower` — moc umowna (kW)
- `tariffGroupName` — nazwa grupy taryfowej (np. `"G12"`; portal skraca niektóre — `TARIFF_GROUP_ALIASES`)
- `detailedStatus` — status licznika
- `meters[]` — historia fizycznych liczników `{serialNumber, typeName, assemblyDate, disassemblyDate}`
- `agreements[]` — umowy: `from`/`to` to lokalne północe w ms, `to` wyłącznie (grupa taryfowa z historii umów)
- `currentValues[]` — aktualne odczyty energii:
  - `measurementId=1` → energia czynna pobrana, `2` → oddana
  - `measurementId=3`–`6` → energia bierna, kwadranty I–IV (`unit.symbol="Varh"`); u części liczników są w `currentValues` (#61), u innych tylko w `billingWeekData`. Integracja ich nie używa — sensory energii powstają wyłącznie dla `MEASUREMENT_ID_CONSUMPTION`/`MEASUREMENT_ID_GENERATION` (numeracja inna niż `MeasurementType` endpointu statystyk)
  - `valueNoZones.value` — suma stref (kWh); `valueZone1.value`, `valueZone2.value`, … — per strefa
  - `ppeZones[]` — nazwy stref np. `["Dzień 1.8.1", "Noc 1.8.2"]`
  - `readingDate` — timestamp ostatniego odczytu (ms)
  - `unit.symbol="Wh"`, `unit.scaler=3` → wartości są w kWh
- `billingWeekData[]` — segmenty dzienne przeplatane segmentami całego okresu rozliczeniowego (skill `instalacja-z-licznika`)
- `wmbusStatus`, `p1Status`, `hanAvailable`, `switchState`, `drvSwitchLoadStatus`, `transmissionStatus` — sensory diagnostyczne

Liczba faz instalacji nie występuje w żadnym endpoincie (sprawdzone: dashboard PPE, `/user/ppes` — tylko `connectionVoltage: "nN"` i `bestMeterCategory: "AMI"`, `/queryParams/measuredValues/ppe/{id}` — pusta lista).

Stany portów HAN odwzorowują ikonki portalu (`js/app/portHan/view/han-status-icons.html`): `hanAvailable = false` → `not_supported`; `wmbusStatus`/`p1Status` `null`/`0` → `inactive`, `1` → `active`, `2` → `in_progress` (wniosek w realizacji), `3` → `waiting_for_meter`; nieznany kod → stan nieznany. `switchState` to stan członu wykonawczego (przekaźnika zdalnego odłączania): `0` → `off` (czerwona ikonka), `1` → `removed` (czarna), `2` → `warning` (pomarańczowa), `3` → `on` (zielona) — kody i kolory z klas CSS, znaczenie słowne wywnioskowane. `drvSwitchLoadStatus` to tekst tooltipa (zwykle pusty) — trafia do atrybutu `load_status` tylko gdy niepusty.

## Wiadomości (powiadomienia)

```
POST /notification/
Content-Type: application/json

{"ppes": [12345, -1], "groups": null, "timeRange": 6, "timeStart": "2026-10-10", "timeEnd": "2026-10-11"}
```

Zakładka „Wiadomości” (`#!/ems/powiadomienia`). `ppes` to ID licznika i `-1` — wiadomości do wszystkich odbiorców (np. przerwa techniczna). `timeRange` (`NotificationTimeRange`): 1 = doba, 2 = tydzień, 3 = miesiąc, 4 = rok (od `timeStart`), 5 = wszystkie (daty jako napis `"null"`), 6 = własny przedział (`timeStart`–`timeEnd`, oba włącznie). Rok i wszystkie odpowiadają wyraźnie wolniej.

Odpowiedź to lista wiadomości (znaczenie pól z frontendu `dist/js/app.js` i szablonów `js/app/messages/view/messages-main.html`, `js/app/dashboardPGE/view/message-modal.html`):
- `id` — wspólne dla wszystkich odbiorców wiadomości `-1`
- `title`, `content` — frontend wyświetla treść jako tekst, nie HTML
- `notificationCategory` — kolumna „Kategoria”; `date` — data otrzymania (ms)
- `ppeCodes` — numery PPE wiadomości; pusty napis dla wiadomości do wszystkich
- `isRead` — frontend oznacza przez `POST /notification/read/{id}` po zamknięciu okna
- `hasFile`, `fileName` — załącznik z `GET /notification/attachment/{id}` (wymaga sesji)
- `expiryDate` — ms albo `null`; frontend jej nie używa. W jedynym znanym przykładzie (prace 16:30–18:00) wypada o 16:15
- `presentedAfterLogin`, `presentedAfterEveryLogin` — okno po zalogowaniu; frontend bierze je z `GET /notification/count` (`{count, notificationsAfterLogin}`)

`POST /notification/read/{id}` — bez treści i nagłówków CSRF; sukces = 200 albo 204 (potwierdzone 2026-10-11: 200, 5 B) — `EneaApiClient.mark_notification_read`, `_request(..., post=True, parse=False)`.

Nieużywane: `GET /notification/count`, `GET /notification/unique/{max}`, `GET /notification/attachment/{id}`.

## Statystyki historyczne — single day (legacy)

`GET /consumption/{ppeId}/1/{date}/{measurementType}/{resolution}`

| Parametr | Opis |
|----------|------|
| `ppeId` | pole `id` z `/user/ppes` |
| `date` | `YYYY-MM-DD` |
| `measurementType` | 1=energia pobrana, 5=energia oddana, 4=moc pobrana, 9=moc oddana |
| `resolution` | 1=15 min (96 wpisów), 2=60 min (24 wpisy) |

## Statystyki historyczne — zakres dat

`GET /consumption/{ppeId}/{startDate}/{endDate}/{measurementType}/{resolution}[/{dataSource}]`

| Parametr | Opis |
|----------|------|
| `startDate`, `endDate` | `YYYY-MM-DD`, oba włącznie |
| `measurementType` | jak wyżej |
| `resolution` | 2=60 min (zalecane; 24 wpisy × liczba dni) |
| `dataSource` | opcjonalny, tylko licznik prosumenta: 1=przed bilansowaniem (domyślnie), 2=po bilansowaniu (energia, 60 min lub grubsza) |

Kolejność segmentów z frontendu (`dist/js/app.js`): polyfill `Object.prototype.join` skleja wartości obiektu zapytania (`id, dateFrom, dateTo, measurementId, dayGranulation, dataSourceId`) przez `/`. Dla innych liczników portal nie wysyła szóstego segmentu.

Kluczowe pola:
- `valuesToTable[]` — płaska lista slotów godzinowych, `timeId` powtarzający się per dzień (godzina doby)
- `values[]` — dla krótkiego zakresu te same sloty; dla kilku miesięcy **sumy miesięczne** (`timeId` = numer miesiąca, pozycja `tarifZoneId: -1` z sumą stref, `integrationEnd` przesunięty — w zrzucie marzec–październik 2026 marzec → 31.05 23:59:59; bieżący niepełny miesiąc bez wpisu). 41 dni (16.09–26.10.2026) — **dzienne** (`timeId` = dzień miesiąca), pół roku (01.05–26.10.2026) — **tygodniowe** (26 wpisów); też z `tarifZoneId: -1`. Kod bierze **dłuższe** z pól `values`/`valuesToTable`, więc sumy nigdy nie trafiają do statystyk jako godziny
- `valuesToTable[].integrationEnd` — koniec godziny slotu (ms epoki); źródło dokładnego czasu (`slot_start_dt`), odporne na DST — używane zamiast `timeId`
- `items[].tarifZoneId`, `items[].value` (kWh lub kW, `null` gdy brak odczytu)
- `items[].status` — `0` przy `value: null` (także dla strefy, do której godzina nie należy), `1` zwykła wartość, `2` w dniu montażu do godziny montażu włącznie oraz w sumach miesięcznych
- `zones[]` — `{id, name}` wspólne dla zakresu (np. `{id: 1, name: "Dzień"}`)
- `valuesWinterToTable[]` / `valuesWinter[]` — puste poza dobą zmiany czasu na zimowy; wtedy druga 02:00–03:00. W zakresach z sumami w `values` `valuesWinter` jest puste, powtórzona godzina jest w `valuesWinterToTable`
- Zwykle 24 sloty na dobę, **23 w dniu zmiany na letni** (brak `timeId` 2); doba zmiany na zimowy ma w `valuesToTable` 24 sloty, 25. w `valuesWinterToTable`

**Doba 25 h** (zrzut 2026-10-25): `valuesToTable` ma 24 sloty po godzinie ściennej (`timeId` 1–24), a druga 02:00–03:00 przychodzi osobno z tym samym `timeId` 3. `integrationEnd` pierwszej 01:00–02:00 i 02:00–03:00 jest o godzinę za późno (jak w czasie zimowym). `_merge_repeated_hours` (`parsing.py`) wstawia powtórzony slot za slot o tym samym `timeId` i nadaje wszystkim slotom doby kolejne rzeczywiste godziny od lokalnej północy (tylko gdy liczba slotów równa się długości doby). Lokalne `datetime` z tą samą strefą porównują się po czasie ściennym z pominięciem `fold` — sortuj i porównuj godziny po `.timestamp()`.

Wydajność: 6 miesięcy ~2 s, rok ~5,5 s, 3 lata ~26 s (5,5 MB).

Licznik wysyła dane za poprzedni dzień zwykle między północą a 6:00 (OTUS3), więc przy interwale 3,5 h trafiają do HA zwykle przed 10:00. Wcześniej doba ma komplet slotów z `value: null` (`status: 0`).

## Obsługa sesji

- aiohttp `CookieJar` zarządza ciasteczkiem `PER_JSESSIONID`
- Przy 401/403 `_request()` ponawia logowanie i powtarza żądanie (z `asyncio.Lock` — bez wielokrotnego re-auth przy równoległych żądaniach)
- Po restarcie HA sesja jest tracona — `get_meters()` wywołuje `authenticate()`
- Permanentny błąd auth → `ConfigEntryAuthFailed` → reauth w UI. Zmiana danych logowania przez użytkownika: **reconfigure flow**
- Reauth i reconfigure sprawdzają, czy konto ma licznik wpisu (`get_meters`, błąd `meter_not_on_account`), i zapisują nowe dane logowania **we wszystkich wpisach tego konta**, których liczniki nowe konto widzi (z `meter_id` z nowego konta), po czym je przeładowują i zamykają ich reauth. Wpis ze starym hasłem oddawałby je wspólnemu klientowi przy każdym setupie (`update_credentials`)
- Wiele liczników na koncie: współdzielony `EneaAccount` (`EneaApiClient` i `EneaNotifications`) w `hass.data[DOMAIN][username]`. Konto pamięta wpisy (`entry_ids`, także z nieudanym setupem); `_async_release_account` szuka konta po `entry_id`, nie po loginie — przy unload wpisu ze zmienionym loginem `entry.data` wskazuje już nowy
- **Sesję zamyka konto, nie HA**: `async_create_clientsession(hass, auto_cleanup=False)`. Sesja z `auto_cleanup` zamykała się z wpisem, w którego setupie powstała — pozostałe liczniki konta zostawały z martwym klientem. Konto zamyka sesję, gdy znika jego ostatni wpis (`EneaAccount.async_close`), a przy zatrzymaniu HA — nasłuch `EVENT_HOMEASSISTANT_CLOSE`
- Każde żądanie ma limit `REQUEST_TIMEOUT_SECONDS` (z odczytem treści); przekroczenie i zerwane połączenie to `EneaApiError`

## Dodawanie endpointu

1. **`const.py`** — dodaj URL
2. **`connector.py`** — metoda wywołująca `await self._request(url, "label")`
3. **`coordinator.py`** — rozszerz `_async_update_data()`; gdy dane urosną, zamień `dict` na własny dataclass
4. **`sensor.py`** — opisy w `SENSOR_DESCRIPTIONS` lub nowa klasa
5. Zrzut odpowiedzi do testów — skill `zrzut-portalu`
