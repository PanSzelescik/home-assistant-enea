---
name: zrzut-portalu
description: Fixture'y z prawdziwych odpowiedzi Portalu Odbiorcy Enea — zapis zrzutu w data/, anonimizacja scripts/anonymize_fixtures.py, testy w tests/test_real_data.py, FakePortal, serwer HTTP testów. Użyj przy dodawaniu zrzutu, nowego fixture'a albo testu na prawdziwych danych.
---

# Zrzuty Portalu Odbiorcy Enea

`tests/fixtures/portal/` zawiera zanonimizowane odpowiedzi z prawdziwego konta (G12, OTUS3 zamontowany 2026-03-20 12:12, wcześniej MT174 bez danych AMI). Powstają skryptem `scripts/anonymize_fixtures.py` z surowych zrzutów w `data/` (gitignored; nazwy plików jak ścieżka żądania, np. `consumption_id_2026-03-27_2026-04-02_1_2.json`):

- identyfikatory (ID licznika, PPE, adres, numery seryjne, ID i numery umów) zastępowane zmyślonymi (`12345`, `590310600000001234`); skrypt odmawia zapisu, gdy którykolwiek oryginalny identyfikator zostałby w wyniku,
- w wiadomościach (`notification.json` → `notifications.json`) numery PPE konta w `ppeCodes` zastępowane zmyślonym; ID licznika jest tylko w treści żądania,
- każda wartość energii i mocy (`value`, `consumption`, `consumptionForReport`, `sumConsumption`) mnożona przez `SCALE` (0,83) — repo jest publiczne i należy do właściciela konta, więc profil zużycia byłby mu przypisywalny; kształt danych (luki, `null`, zera, strefy, doby DST) zostaje.

**Nigdy** nie przepisuj wartości z `data/` do kodu, testów, dokumentacji, commitów ani PR.

## Nowy zrzut

Zapisz odpowiedź w `data/`, uruchom `uv run python scripts/anonymize_fixtures.py` i dopisz test w `tests/test_real_data.py`.

Doba 25 h: `range_2026-10-19_2026-10-26_1` (tydzień), `range_2026-10-25_2026-10-25_1` (sam dzień, jak przy codziennym uzupełnianiu) i `range_2026-09-16_2026-10-26_1` (sześć tygodni z sumami dziennymi w `values`). Półroczny 01.05–26.10 sprawdzony, ale nie w repo — za duży.

## Gdzie fixture'y są używane

- `FakePortal` (`tests/ha_instance.py`) odpowiada z fixture'ów i zapisuje żądania (wiadomości: `notifications`, filtrowane po dacie otrzymania, `fail_notifications_with`; `mark_notification_read` ustawia `isRead`, `fail_read_with`).
- **Klient HTTP** (`tests/test_portal_http.py`): lokalny serwer aiohttp z tymi samymi ścieżkami co portal, logowaniem i sesją w ciasteczku `PER_JSESSIONID` (wygasa na żądanie), stroną przerwy technicznej (HTML z kodem 200) i odpowiedziami z fixture'ów. Adresy `URL_*` w `connector.py` są na czas testu przestawiane na serwer.
- Test kontraktu z `enea_prices` porównuje harmonogram G12 ze strefami portalu z fixture'a.
