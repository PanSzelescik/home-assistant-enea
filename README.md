# Enea Licznik — Home Assistant Integration

Nieoficjalna integracja Home Assistant dla liczników zdalnego odczytu (AMI) Enea Operator.
Pozwala na monitorowanie danych licznika bezpośrednio z Portalu Odbiorcy Enea.

## Wymagania

- Home Assistant 2026.3.3 lub nowszy
- Zweryfikowane konto na [portalodbiorcy.operator.enea.pl](https://portalodbiorcy.operator.enea.pl/)
- Licznik zdalnego odczytu (AMI) od Enea Operator

<!-- ha-marketplace:exclude-start -->
## Instalacja

### Przez Marketplace (zalecane)

[![Otwórz w Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=PanSzelescik&repository=home-assistant-enea&category=integration)

Marketplace jest wbudowany w Home Assistant od wersji 2026.11. Integracja jest w jego domyślnym katalogu — nie trzeba dodawać własnego repozytorium:

1. Kliknij przycisk powyżej lub otwórz **Ustawienia → Marketplace** i wyszukaj **Enea Licznik**
2. Kliknij **Zainstaluj** — Home Assistant od razu przejdzie do konfiguracji

Starszy Home Assistant (przed 2026.11) ma w tym miejscu HACS: [otwórz integrację w HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=PanSzelescik&repository=home-assistant-enea&category=integration), kliknij **Pobierz** i uruchom ponownie Home Assistant.

### Ręczna instalacja

1. Pobierz zawartość folderu `custom_components/enea/` z tego repozytorium
2. Skopiuj go do `<config_dir>/custom_components/enea/`
3. Uruchom ponownie Home Assistant
<!-- ha-marketplace:exclude-end -->

## Konfiguracja

[![Otwórz Home Assistant i zacznij konfigurację integracji.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=enea)

1. Kliknij przycisk powyżej lub przejdź do **Ustawienia → Urządzenia i usługi → Dodaj integrację** i wyszukaj **Enea Licznik**
2. Wprowadź adres e-mail i hasło z Portalu Odbiorcy Enea
3. Wybierz licznik (PPE) z listy — każdy pokazuje kod PPE, taryfę i adres
4. Ustaw interwał odświeżania i wybierz, które typy statystyk pobierać (domyślnie: energia pobrana i oddana; moc domyślnie wyłączona)
5. Gotowe! Historia energii pobiera się automatycznie w tle — sensory są dostępne od razu

Typ statystyk włączony później w opcjach integracji (np. moc) też dostaje swoją historię — integracja pobiera ją jednorazowo w tle, bez ponownego pobierania pozostałych.

## Statystyki historyczne godzinowe

Po dodaniu integracji automatycznie pobierane są historyczne dane energii i mocy z granularnością **godzinową**. Dane są wstrzykiwane jako **statystyki zewnętrzne** Home Assistant, co pozwala wyświetlić pełną historię w panelu Energia z prawidłowymi timestampami.

> **Kiedy dostępne:** Licznik wysyła dane za poprzedni dzień zwykle między północą a 6:00, a w Home Assistant pojawiają się przy najbliższym odświeżeniu (domyślnie co 3,5 godziny). Integracja automatycznie sprawdza dostępność przy każdym odświeżeniu i pobiera brakujące dni. Jeśli Portal Odbiorcy Enea w ogóle nie opublikuje danych za dany dzień (zdarza się sporadycznie), integracja czeka 3 dni, a potem wpisuje dla niego zerowe zużycie — dzięki temu luka nie zaburza statystyk kolejnych dni. Gdy dane później się pojawią, wystarczy ponownie uruchomić **`enea.backfill`** dla tego dnia, żeby je poprawnie zaimportować.

### Dostępne statystyki

| Statystyk | Typ | Opis |
|-----------|-----|------|
| `enea:{numer_PPE}_energia_pobrana` | kWh | Energia pobrana — suma wszystkich stref |
| `enea:{numer_PPE}_energia_pobrana_dzien` | kWh | Energia pobrana — strefa dzienna (G12/G13) |
| `enea:{numer_PPE}_energia_pobrana_noc` | kWh | Energia pobrana — strefa nocna (G12/G13) |
| `enea:{numer_PPE}_energia_oddana` | kWh | Energia oddana (fotowoltaika) — suma |
| `enea:{numer_PPE}_moc_pobrana` | kW | Chwilowa moc pobrana — suma |
| `enea:{numer_PPE}_moc_pobrana_dzien` | kW | Chwilowa moc pobrana — strefa dzienna |
| *(analogicznie dla oddanej)* | | |

Liczba statystyk strefowych zależy od taryfy (G11 = brak stref, G12 = 2 strefy, G13 = 3 strefy). Nazwy stref są pobierane dynamicznie z API.

> `{numer_PPE}` to numer PPE Twojego licznika (18 cyfr, np. `590310600000000001`).

### Konfiguracja Energy Dashboard

Aby zobaczyć dane historyczne w panelu Energia:

1. **Ustawienia → Energia → Sieć elektryczna**
2. Kliknij **Dodaj zużycie** i wyszukaj `enea:{numer_PPE}_energia_pobrana`
3. Jeśli masz fotowoltaikę, dodaj **Energia zwrócona**: `enea:{numer_PPE}_energia_oddana`
4. Opcjonalnie: jeśli masz zainstalowaną integrację `enea_prices`, w konfiguracji źródła energii możesz wskazać statystykę kosztów jako **encję śledzącą całkowite koszty** — np. `enea:{numer_PPE}_koszt_energii_pobrana_dzien` (szczegóły niżej, sekcja **Koszty energii**)

> **Uwaga:** Nie dodawaj sensorów `sensor.enea_...` do wykresu zużycia — używaj statystyk zewnętrznych `enea:...`, które mają prawidłowe znaczniki czasu.

## Koszty energii (opcjonalne)

Integracja obsługuje automatyczne obliczanie kosztów energii we współpracy z oddzielną integracją [`enea_prices`](https://github.com/PanSzelescik/home-assistant-enea-prices). Funkcja ta jest całkowicie opcjonalna — jeśli `enea_prices` nie jest zainstalowane, żadna funkcjonalność Enea Licznik nie jest ograniczona.

### Wymagania

- Zainstalowana i skonfigurowana integracja [`enea_prices`](https://github.com/PanSzelescik/home-assistant-enea-prices) z taryfą odpowiadającą taryfie licznika (np. G12)

### Działanie

Gdy obie integracje są skonfigurowane i taryfy się zgadzają, Enea Licznik automatycznie:

- Wstrzykuje godzinowe **statystyki zewnętrzne** kosztów w PLN (`enea:{numer_PPE}_koszt_...`), obliczone na podstawie danych energetycznych i cennika z `enea_prices` — to ich używasz w panelu Energia (tak jak statystyk energii)
- Tworzy **sensory szacowania rachunku** i **encje daty odczytu** (szczegóły niżej)

**Zmiana grupy taryfowej.** Koszt każdego dnia liczony jest cennikiem grupy taryfowej z umowy, która obowiązywała tego dnia (lista umów z Portalu Odbiorcy Enea). Jeśli np. licznik był do grudnia 2025 w G11, a potem w G12w, dni G11 dostaną ceny G11 — o ile w `enea_prices` dodasz też wpis dla G11. Bez takiego wpisu te dni zostają bez kosztów (lepiej niż wycenione stawkami i strefami G12w). Dodanie lub usunięcie wpisu przelicza historię kosztów automatycznie.

### Konfiguracja Energy Dashboard z kosztami

Aby śledzić koszty w panelu Energia:

1. **Ustawienia → Energia → Sieć elektryczna**
2. Kliknij ikonę edycji przy dodanym źródle zużycia energii
3. W polu **Encja śledząca całkowite koszty** wybierz odpowiednią statystykę kosztów `enea:{numer_PPE}_koszt_energii_pobrana_dzien` (lista jest filtrowana po walucie PLN; właściwą pozycję rozpoznasz po prefiksie `enea:`)

> **Aktualizacja z wersji ≤ 1.2:** Wcześniej koszty były podpięte pod encję `sensor.…_koszt_…`. Od **1.3** są zewnętrznymi statystykami `enea:…_koszt_…` (naprawia to konflikt z rekorderem HA powodujący błędy `UNIQUE constraint`). Po aktualizacji **przepnij** w panelu Energia źródło kosztów na `enea:…_koszt_…`, a starą statystykę encji `sensor.…_koszt_…` możesz usunąć (*Narzędzia deweloperskie → Statystyki*).

### Szacowanie rachunku

Gdy `enea_prices` jest skonfigurowane, dla każdego licznika tworzone są dwie edytowalne encje daty i dwa sensory szacunkowego kosztu:

| Encja | Opis |
|-------|------|
| Data poprzedniego odczytu | Wpisz datę poprzedniego odczytu licznika (d1) |
| Data ostatniego odczytu | Wpisz datę ostatniego odczytu licznika (d2) |
| Szacowany rachunek – poprzedni okres | Szacunkowy koszt za okres `(d1, d2]` — ostatni rozliczony rachunek |
| Szacowany rachunek – bieżący okres | Szacunkowy koszt za okres `(d2, wczoraj]` — narastający bieżący rachunek |

Kwota brutto w PLN obliczana metodą zbliżoną do faktury Enea: zużycie z każdej godziny przypisane do strefy według harmonogramu taryfy i wycenione cennikiem obowiązującym tego dnia (także cennikiem wcześniejszej grupy taryfowej, jeśli okres obejmuje zmianę grupy), każda pozycja kosztowa zaokrąglana do 2 miejsc po przecinku po cenach netto, VAT 23% doliczany raz do sumy końcowej. Gdy część okresu przypada na grupę taryfową bez wpisu w `enea_prices`, jej zużycie nie jest wyceniane i pokazuje je atrybut `unpriced_kwh`.

Sensory rachunku mają dodatkowe atrybuty: `start`, `end`, `months`, `distribution_months`, `total_netto`, `energy_netto`, `trade_fee_netto` (opłata handlowa, tylko przy cenach z umowy w Enea Ceny), `distribution_netto`, `fixed_network_netto`, `fixed_transition_netto`, `fixed_capacity_netto`, `fixed_subscription_netto`, `kwh_{strefa}`, `energy_{strefa}_netto`, `variable_network_{strefa}_netto`, `quality_{strefa}_netto`, `oze_{strefa}_netto`, `cogeneration_{strefa}_netto`.

Opłaty stała sieciowa, przejściowa i mocowa są liczone według stawek każdego dnia. Okres o długości pełnych miesięcy (z tolerancją kilku dni na przesunięcie dnia odczytu) kosztuje dokładnie tyle miesięcy, jak na fakturze — np. 2 za okres 07.06–05.08; inny okres (np. ucięty zmianą umowy albo jeszcze trwający) — proporcjonalnie do liczby dni danego miesiąca (`distribution_months`). Abonament i opłata handlowa są naliczane miesięcznie (`months`), ze stawką z ostatniego wycenionego dnia miesiąca: miesiąc poprzedniego odczytu należy do poprzedniego rachunku; okno w obrębie jednego miesiąca ma jedną opłatę. To nadal szacunek — podziały i zaokrąglenia pozycji na fakturze, indywidualne zasady oferty oraz rozliczenie wcześniej pobranych opłat mogą powodować różnice.

Okres rachunku zaczyna się dzień po „Dacie poprzedniego odczytu”, więc ustaw ją na **dzień przed pierwszym dniem okresu z faktury** (np. dla faktury za 1.01–12.12: 31.12 poprzedniego roku i 12.12). Sensor pokazuje **brutto**; atrybut `total_netto` pozwala porównać sumę netto z faktury.

#### Prosumenci w systemie opustów

Prosument przyłączony do 31.03.2022 rozlicza energię oddaną w systemie opustów: z każdej kWh oddanej do sieci odbiera bez opłat 0,8 kWh (instalacja do 10 kW) albo 0,7 kWh (powyżej 10 kW). Za tak odebraną energię nie płaci ani ceny energii, ani opłat sieciowej zmiennej i jakościowej. OZE i kogeneracja są naliczane od całej energii pobranej po bilansowaniu godzinowym, przed opustem; opłaty stałe zostają.

Po wybraniu współczynnika w opcji **System opustów**:

- **szacowany rachunek** liczy energię, opłatę sieciową zmienną i jakościową tylko od nadwyżki poboru. OZE i kogeneracja pozostają od całego poboru po bilansowaniu godzinowym. Energia oddana (× współczynnik) rozlicza najpierw pobór w tej samej strefie, a nadwyżka przechodzi na pozostałe strefy — od strefy z najwyższą stawką sieciową zmienną. Dochodzą atrybuty `returned_kwh_{strefa}` (energia oddana), `billed_kwh_{strefa}` (zużycie po opuście) i `net_metering_left_kwh` (niewykorzystany opust w okresie);
- **koszt energii oddanej** w panelu Energia (`enea:…_koszt_energii_oddana_…`) jest liczony jako współczynnik × cena energii pobranej bez OZE i kogeneracji. Zmiana opcji lub tej wyceny przelicza historię kosztów.

Szacunek nie uwzględnia nadwyżki przeniesionej z wcześniejszych okresów (energia oddana jest ważna 12 miesięcy). Przy net-billingu (przyłączenie od 1.04.2022) zostaw opcję **Brak**.

### Która taryfa będzie tańsza?

Integracja liczy koszty tylko w grupie taryfowej, w której jesteś, i nie porównuje grup. Do porównania służy **Kalkulator taryf** w [Portalu Odbiorcy Enea](https://portalodbiorcy.operator.enea.pl/portalOdbiorcy/#!/ems/kalkulator-taryf). Na podstawie godzinowych odczytów z Twojego licznika liczy koszt dystrybucji w każdej grupie (G11, G12, G12w, G12sezON, G13active). Ceny energii w każdej strefie wpisujesz sam, z faktury albo z oferty sprzedawcy.

Kalkulator wymaga danych z ostatnich 12 miesięcy kompletnych w co najmniej 92%, więc po niedawnym montażu licznika albo zmianie umowy nie przeprowadzi symulacji. Wtedy skorzystaj z [kalkulatora taryf na profilach standardowych](https://www.operator.enea.pl/kalkulator-taryf) na stronie Enea Operator.

### Automatyczne przeładowanie

Jeśli `enea_prices` zostanie zainstalowane po Enea Licznik, integracja Enea automatycznie się przeładuje — nie jest wymagane ręczne przeładowanie.

## Encje

### Sensory energii

Widoczne w panelu **Energia** Home Assistant. Liczba sensorów strefowych zależy od taryfy (G11 = brak stref, G12 = 2 strefy, G13 = 3 strefy).

| Encja                   | Opis | Przykład |
|-------------------------|------|---------|
| Energia pobrana         | Całkowite zużycie energii (suma stref) | 0,6580 kWh |
| Energia pobrana – Dzień | Zużycie w strefie dziennej | 0,6580 kWh |
| Energia pobrana – Noc   | Zużycie w strefie nocnej | 0,0000 kWh |
| Energia oddana          | Całkowita energia oddana do sieci (suma stref) | 0,1080 kWh |
| Energia oddana – Dzień  | Energia oddana w strefie dziennej | 0,1080 kWh |
| Energia oddana – Noc    | Energia oddana w strefie nocnej | 0,0000 kWh |

### Szacowanie rachunku *(wymaga enea_prices)*

Tworzone gdy integracja `enea_prices` jest skonfigurowana z pasującą taryfą.

| Encja | Opis | Przykład |
|-------|------|---------|
| Data poprzedniego odczytu | Edytowalna data d1 | 2026-03-20 |
| Data ostatniego odczytu | Edytowalna data d2 | 2026-04-06 |
| Szacowany rachunek – poprzedni okres | Koszt za `(d1, d2]` | 157,43 PLN |
| Szacowany rachunek – bieżący okres | Koszt za `(d2, wczoraj]` | 807,67 PLN |

### Sensory diagnostyczne

| Encja | Opis | Przykład                    |
|-------|------|-----------------------------|
| Grupa taryfowa | Nazwa grupy taryfowej | G12                         |
| Moc umowna | Moc umowna | 14 kW                       |
| Status | Status licznika | Aktywny_Pod napięciem...    |
| Adres | Adres punktu poboru energii | Pastelowa 8, 60-198, Poznań |
| Ostatni odczyt | Data i godzina ostatniego odczytu z licznika | 2 marca 2026, 14:32         |
| Model licznika | Model aktualnie zamontowanego licznika | OTUS3                       |
| Typ instalacji | Jednofazowa / Trójfazowa — wnioskowany z modelu licznika lub mocy umownej (≥ 12 kW); gdy nie da się ustalić: nieznany | Trójfazowa                  |
| Transmisja z licznikiem | Czy licznik przesyła dane do Enei | Połączono                   |
| Port HAN dostępny ¹ | Czy licznik obsługuje port HAN | Włączony                    |
| Port HAN – Wireless M-Bus ¹ | Stan portu HAN Wireless M-Bus: Nieaktywny / Aktywny / Wniosek w realizacji / Oczekiwanie na licznik / Niedostępny dla licznika | Nieaktywny                  |
| Port HAN – P1 ¹ | Stan portu HAN P1 (stany jak wyżej) | Nieaktywny                  |
| Przekaźnik licznika ¹ | Stan przekaźnika do zdalnego odłączania zasilania: Załączony / Wyłączony / Ostrzeżenie / Brak przekaźnika | Załączony                   |
| Początek okresu rozliczeniowego | Pierwszy dzień bieżącego okresu na fakturze, wykryty z Portalu Odbiorcy Enea (eksperymentalne) | 6 sierpnia 2026             |
| Statystyki aktualne do | Ostatni dzień zaimportowany do statystyk Energy Dashboard — pozwala zauważyć opóźnienia lub luki w danych Portalu Odbiorcy Enea | 7 października 2026         |

¹ Domyślnie wyłączone — włączysz je w ustawieniach encji urządzenia. Dotyczy nowo dodanych liczników; u istniejących zostają tak, jak były.

## Wiadomości z Portalu Odbiorcy Enea

Wiadomości z zakładki **Wiadomości** w Portalu Odbiorcy Enea (np. zapowiedź prac serwisowych portalu) pojawiają się w Home Assistant jako powiadomienia — z treścią, kategorią i datą otrzymania. Integracja sprawdza je przy każdym odświeżeniu: za pierwszym razem pobiera całą historię, potem tylko dni od ostatniego sprawdzenia. Wyłączysz to opcją **Pokazuj wiadomości z Portalu Odbiorcy Enea**.

Powiadomienie dostaje tylko wiadomość, której integracja jeszcze nie widziała i którą portal wciąż by pokazał:

- nie minęła jej data ważności (gdy ją ma),
- wiadomość, którą portal pokazuje po każdym zalogowaniu, pojawi się nawet przeczytana,
- pozostałe muszą być nieprzeczytane w Portalu Odbiorcy Enea; wiadomość bez daty ważności, której portal nie pokazuje po zalogowaniu, nie może być starsza niż 30 dni.

Powiadomienie wisi, dopóki go nie zamkniesz — także po restarcie Home Assistant, który sam swoich powiadomień nie pamięta. Zamknięcie powiadomienia oznacza wiadomość jako przeczytaną w Portalu Odbiorcy Enea, tak jak zamknięcie jej okna w portalu (gdy portal akurat nie odpowiada, integracja ponowi to przy następnym sprawdzeniu). Zamknięte powiadomienie nie wraca. Załącznik pobierzesz z portalu — powiadomienie podaje jego nazwę i link do zakładki **Wiadomości**.

Kilka liczników na jednym koncie sprawdza wiadomości wspólnie — jednym zapytaniem o wszystkie liczniki z włączoną opcją. Wiadomość wysłana do wszystkich odbiorców pojawia się raz.

## Opcje

Dostępne przez **Ustawienia → Urządzenia i usługi → Enea → Konfiguruj**:

| Opcja | Domyślnie | Opis |
|-------|-----------|------|
| Interwał odświeżania | 3h 30min | Jak często odpytywać Portal Odbiorcy Enea (minimum 30 min) |
| Pobieraj statystyki energii pobranej | Tak | Wyłącz jeśli chcesz oszczędzić requesty do API |
| Pobieraj statystyki energii oddanej | Tak | Wyłącz jeśli nie masz fotowoltaiki ani innego źródła generacji |
| Pobieraj statystyki mocy pobranej | Nie | Godzinowe dane mocy czynnej pobranej (kW) |
| Pobieraj statystyki mocy oddanej | Nie | Godzinowe dane mocy czynnej oddanej (kW); wyłącz jeśli nie masz fotowoltaiki |
| Pokazuj wiadomości z Portalu Odbiorcy Enea | Tak | Wiadomości z portalu jako powiadomienia Home Assistant — patrz [Wiadomości z Portalu Odbiorcy Enea](#wiadomości-z-portalu-odbiorcy-enea) |
| System opustów | Brak | Tylko licznik prosumenta: współczynnik 0,8 (instalacja do 10 kW) lub 0,7 (powyżej 10 kW) dla prosumentów przyłączonych do 31.03.2022 — patrz [Prosumenci w systemie opustów](#prosumenci-w-systemie-opustów) |

Zmiana opcji powoduje natychmiastowe przeładowanie integracji. Wyłączenie danego kierunku ukrywa też odpowiednie sensory energii i kosztów.

Jeśli masz kilka liczników na tym samym koncie, integracja loguje się tylko raz i współdzieli sesję między licznikami.

### Ręczne odświeżanie

Możesz wymusić natychmiastowe pobranie danych przez akcję **`enea.refresh`**:

**Narzędzia deweloperskie → Akcje → `enea.refresh`** → wybierz urządzenie → Wywołaj

Jeśli nie wybierzesz urządzenia, zostaną odświeżone wszystkie skonfigurowane liczniki.

### Uzupełnianie historii (backfill)

Jeśli chcesz zaimportować statystyki dla konkretnego zakresu dat (np. dosięgnąć dalej niż początkowy backfill lub ponownie zaimportować problematyczny okres), użyj akcji **`enea.backfill`**:

**Narzędzia deweloperskie → Akcje → `enea.backfill`**

Dostępne parametry (wszystkie opcjonalne):

| Parametr | Opis |
|----------|------|
| Urządzenie | Konkretny licznik; puste = wszystkie |
| Data początkowa | Pierwsza data do zaimportowania (YYYY-MM-DD) |
| Data końcowa | Ostatnia data (domyślnie: wczoraj) |
| Liczba dni wstecz | Alternatywa dla dat — ile dni wstecz od wczoraj |
| *(brak parametrów)* | Domyślnie importuje ostatnie 30 dni |

Data końcowa wcześniejsza niż początkowa albo liczba dni spoza zakresu 1–365 kończy akcję błędem. Akcja czeka, aż skończy się trwający import historii albo inne wywołanie — statystyki jednego licznika zapisuje naraz tylko jedna operacja.

### Zmiana danych logowania

Aby zmienić adres e-mail lub hasło bez usuwania integracji:

**Ustawienia → Urządzenia i usługi → Enea → menu (⋮) → Zmień konfigurację**

### Diagnostyki

W przypadku problemów pobierz raport diagnostyczny (dane logowania, adres, numer PPE, identyfikatory z Portalu Odbiorcy Enea oraz numery liczników i umów są automatycznie ukrywane; w logach numer PPE jest skracany do ostatnich 4 cyfr):

**Ustawienia → Urządzenia i usługi → Enea → menu (⋮) → Pobierz diagnostyki**

### Naprawy

Integracja zgłasza w **Ustawienia → System → Naprawy**:

- **Niezgodna liczba faz** — gdy typ instalacji wykryty na podstawie licznika nie zgadza się z liczbą faz ustawioną w integracji Enea Ceny (wpływa na opłatę stałą sieciową w szacowanym rachunku). Zgłoszenie znika samo po poprawieniu ustawienia.
- **Nieznany model licznika** — gdy integracja nie zna liczby faz Twojego licznika. Zgłoszenie zawiera link do gotowego zgłoszenia na GitHubie; po dopisaniu modelu w kolejnej wersji zniknie samo. Można je zignorować.

## Znane ograniczenia

- API Enea jest nieoficjalne i może ulec zmianie bez ostrzeżenia
- Odczyty energii są wartościami skumulowanymi — przy wymianie licznika nowe urządzenie zaczyna od 0; integracja automatycznie wykrywa datę i godzinę montażu aktualnego licznika i importuje tylko dane z godzin po montażu, więc historia zaczyna się od momentu wymiany
- Dni z zerowym zużyciem są uwzględniane w statystykach — nie wpływa to na poprawność sum, ponieważ zero nie zmienia wartości skumulowanej
- Dni, dla których Portal Odbiorcy Enea nigdy nie opublikował danych, są po 3 dniach oczekiwania wypełniane zerowym zużyciem zamiast pozostawiać lukę
- Integracja była testowana wyłącznie na taryfie **G12**; działanie na G11, G12w i G13 jest możliwe, ale niezweryfikowane
- Portal Odbiorcy Enea korzysta ze wspólnej platformy obsługującej również innych operatorów — PGE, EDF (E.ON), Lumen, DSR, PGE PWI, Mondi — integracja **może** działać z ich portalami po zmianie adresu bazowego API, ale nie zostało to zweryfikowane

## Rozwiązywanie problemów

- Upewnij się, że logujesz się tymi samymi danymi co na [portalodbiorcy.operator.enea.pl](https://portalodbiorcy.operator.enea.pl/)
- Sprawdź logi Home Assistant (`Ustawienia → System → Logi`) w poszukiwaniu błędów z domeny `enea`

## Testy i pokrycie kodu

Testy uruchomisz lokalnie przez `uv`:

```sh
uv run --locked --group dev coverage run -m pytest -q
uv run --locked --group dev coverage report
uv run --locked --group dev coverage html
```

Raport HTML znajduje się w `htmlcov/index.html`. Pomiar obejmuje linie i rozgałęzienia
całej integracji, także moduły niewykonane przez testy. Testy używają atrap usług
Home Assistant i odpowiedzi HTTP — nie wymagają konta w Portalu Odbiorcy Enea.

Workflow **Tests** uruchamia ten sam pomiar dla pushy i pull requestów. Podsumowanie
pokrycia jest widoczne w podsumowaniu joba, a raporty HTML i XML w artefakcie
`coverage-report`, przechowywanym przez 14 dni. Raporty powstają również po porażce
testów, jeśli pomiar zebrał dane; nie zmienia to wyniku testów na sukces.

Jak przygotować zmianę i pull request — zob. [CONTRIBUTING.md](CONTRIBUTING.md).

## Podziękowania

Inspirowane integracją [Tauron AMIplus](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus) autorstwa [@PiotrMachowski](https://github.com/PiotrMachowski).

Napisane przy pomocy [Claude Code](https://claude.ai/claude-code).

## Prawa autorskie

Logo Enea pochodzi z oficjalnej teczki prasowej Enea S.A.: [media.enea.pl/teczka-prasowa/logotypy](https://media.enea.pl/teczka-prasowa/logotypy). Wszelkie prawa do logotypu należą do Enea S.A.
