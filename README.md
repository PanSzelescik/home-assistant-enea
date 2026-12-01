# Enea Licznik

Nieoficjalna integracja Home Assistant dla liczników zdalnego odczytu (AMI) Enea Operator.
Pobiera z Portalu Odbiorcy Enea te same dane, które widzisz tam po zalogowaniu:

- **godzinowe zużycie** energii pobranej i oddanej — w panelu Energia, od dnia montażu licznika,
- **koszty i szacowany rachunek** — razem z integracją [Enea Ceny](https://github.com/PanSzelescik/home-assistant-enea-prices),
- **wiadomości** z Portalu Odbiorcy Enea jako powiadomienia,
- **informacje o liczniku**: grupa taryfowa, moc umowna, model, transmisja, porty HAN.

## Wymagania

- Home Assistant 2026.3.3 lub nowszy
- Konto w [Portalu Odbiorcy Enea](https://portalodbiorcy.operator.enea.pl/)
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
2. Wpisz adres e-mail i hasło z Portalu Odbiorcy Enea
3. Wybierz licznik (PPE)
4. Wybierz, co pobierać — domyślnie energię pobraną i oddaną

Sensory działają od razu, a historia zużycia pobiera się w tle.

## Panel Energia

Licznik wysyła dane za poprzedni dzień zwykle między północą a 6:00, a integracja pobiera je
przy najbliższym odświeżeniu (domyślnie co 3,5 godziny). Dlatego w panelu Energia nie używasz
sensorów `sensor.enea_…`, tylko **statystyk** `enea:…` — mają zużycie z każdej godziny,
także wstecz.

W **Ustawienia → Energia → Sieć elektryczna** kliknij **Dodaj zużycie** i wybierz:

- **bez kosztów** — `enea:{numer_PPE}_energia_pobrana` (suma stref),
- **z kosztami** (wymaga Enea Ceny) — każdą strefę osobno, np. `enea:{numer_PPE}_energia_pobrana_dzien`,
  i przy niej, w polu **Encja śledząca całkowite koszty**, koszt tej samej strefy:
  `enea:{numer_PPE}_koszt_energii_pobrana_dzien`. Nie dodawaj wtedy sumy — zużycie liczyłoby się dwa razy.

Fotowoltaikę dodasz tak samo, jako **Energia zwrócona**: `enea:{numer_PPE}_energia_oddana`.

Gdy Portal Odbiorcy Enea nie opublikuje danych za jakiś dzień (zdarza się rzadko), integracja
czeka 3 dni, a potem wpisuje dla niego zerowe zużycie, żeby nie zaburzyć kolejnych dni. Jeśli
dane pojawią się później, popraw ten dzień akcją [`enea.backfill`](#uzupełnianie-historii).

## Koszty i szacowany rachunek

Wymagają integracji [Enea Ceny](https://github.com/PanSzelescik/home-assistant-enea-prices)
skonfigurowanej dla tej samej grupy taryfowej co licznik. Gdy jest zainstalowana, a wpisu
brakuje, Naprawy podpowiedzą, żeby go dodać. Enea Licznik przeładuje się sam, gdy wpis powstanie.

**Koszty** w panelu Energia są liczone dla każdej godziny cenami z dnia, w którym ją zużyłeś.
Jeśli zmieniłeś grupę taryfową (np. z G11 na G12w), dodaj w Enea Ceny wpis także dla
poprzedniej grupy — bez niego dni sprzed zmiany zostaną bez kosztów.

**Szacowany rachunek** pokazują dwa sensory: za poprzedni okres rozliczeniowy i za bieżący
(od ostatniego odczytu do wczoraj). Wpisz w encjach **Data poprzedniego odczytu** i **Data
ostatniego odczytu** daty z faktury — każdą **dzień przed** początkiem okresu. Przykład: dla
faktury za 07.06–05.08 wpisz 06.06 i 05.08.

Kwota jest brutto i liczona jak na fakturze Enea: z każdej godziny, w strefach taryfy,
z opłatami stałymi za pełne miesiące. Atrybuty sensora rozbijają ją na pozycje z faktury.
To nadal szacunek — zaokrąglenia i indywidualne warunki oferty mogą dać różnicę kilku groszy
albo złotych.

**Prosument w systemie opustów** (przyłączony do 31.03.2022) ustawia w opcjach współczynnik
0,8 (instalacja do 10 kW) albo 0,7 (powyżej 10 kW). Rachunek odejmuje wtedy opust od energii
i zmiennych opłat dystrybucyjnych, a energia oddana ma w panelu Energia wartość: współczynnik ×
cena energii pobranej. Nadwyżka z wcześniejszych okresów nie jest uwzględniana. Przy
net-billingu zostaw **Brak**.

**Która taryfa będzie tańsza?** Integracja tego nie porównuje. Użyj
[Kalkulatora taryf](https://portalodbiorcy.operator.enea.pl/portalOdbiorcy/#!/ems/kalkulator-taryf)
w Portalu Odbiorcy Enea — liczy koszt dystrybucji każdej grupy z Twoich godzinowych odczytów.
Potrzebuje pełnego roku danych; bez niego skorzystaj z
[kalkulatora na profilach standardowych](https://www.operator.enea.pl/kalkulator-taryf).

## Encje

| Encja | Co pokazuje |
|-------|-------------|
| Energia pobrana / oddana | Stan licznika: suma i każda strefa osobno |
| Szacowany rachunek – poprzedni / bieżący okres | Kwota brutto (z Enea Ceny) |
| Data poprzedniego / ostatniego odczytu | Daty z faktury do szacowania rachunku (z Enea Ceny) |

Encje diagnostyczne: grupa taryfowa, moc umowna, status, adres, ostatni odczyt, model i data
montażu licznika, typ instalacji (1- lub 3-fazowa, wnioskowany z modelu licznika albo mocy
umownej), transmisja z licznikiem, początek okresu rozliczeniowego (eksperymentalne) i
**Statystyki aktualne do** — ostatni dzień w panelu Energia. Porty HAN i przekaźnik licznika
są domyślnie wyłączone; włączysz je w ustawieniach urządzenia.

## Wiadomości z Portalu Odbiorcy Enea

Nowe wiadomości z zakładki **Wiadomości** (np. zapowiedź prac serwisowych) pojawiają się
jako powiadomienia Home Assistant. Integracja pokazuje tylko te, które portal wciąż by Ci
pokazał — zwykle nieprzeczytane i nie starsze niż 30 dni. Zamknięcie powiadomienia oznacza
wiadomość jako przeczytaną w portalu. Załącznik pobierzesz z portalu — powiadomienie ma do
niego link.

## Opcje

**Ustawienia → Urządzenia i usługi → Enea Licznik → Konfiguruj**

| Opcja | Domyślnie | Opis |
|-------|-----------|------|
| Interwał odświeżania | 3 h 30 min | Jak często pytać Portal Odbiorcy Enea (minimum 30 min) |
| Pobieraj statystyki energii pobranej | Tak | |
| Pobieraj statystyki energii oddanej | Tak | Bez fotowoltaiki możesz wyłączyć |
| Pobieraj statystyki mocy pobranej / oddanej | Nie | Godzinowa moc w kW |
| Pokazuj wiadomości z Portalu Odbiorcy Enea | Tak | |
| System opustów | Brak | Tylko licznik prosumenta — patrz wyżej |

Statystyki włączone później pobiorą swoją historię same. Kilka liczników na jednym koncie
loguje się raz.

## Akcje

Uruchomisz je w **Narzędzia deweloperskie → Akcje**. Bez wybranego urządzenia działają na
wszystkich licznikach.

- **`enea.refresh`** — pobiera dane od razu, bez czekania na odświeżenie.

### Uzupełnianie historii

**`enea.backfill`** pobiera statystyki za wybrany okres od nowa: podaj datę początkową
i końcową albo liczbę dni wstecz (1–365). Bez parametrów — ostatnie 30 dni. Użyj, gdy chcesz
poprawić dni wypełnione zerami albo koszty sprzed zmiany cen.

## Gdy coś nie działa

- Zaloguj się tymi samymi danymi na [portalodbiorcy.operator.enea.pl](https://portalodbiorcy.operator.enea.pl/).
  Zmienione hasło wpiszesz w **⋮ → Zmień konfigurację** przy integracji.
- Zajrzyj do **Ustawienia → System → Naprawy**. Integracja zgłasza tam m.in. liczbę faz,
  okres rozliczeniowy albo roczne zużycie ustawione w Enea Ceny inaczej, niż pokazuje licznik —
  przycisk **Napraw** poprawi ustawienie.
- [Zgłoś problem](https://github.com/PanSzelescik/home-assistant-enea/issues/new/choose)
  z raportem diagnostycznym (**⋮ → Pobierz diagnostyki**). Raport nie zawiera danych
  logowania, adresu ani numeru PPE, a logi skracają numer PPE do 4 ostatnich cyfr.

## Ograniczenia

- API Portalu Odbiorcy Enea jest nieoficjalne i może się zmienić bez ostrzeżenia.
- Po wymianie licznika historia zaczyna się od godziny montażu nowego.

## Współtworzenie

Jak uruchomić testy i przygotować pull request — zob. [CONTRIBUTING.md](CONTRIBUTING.md).

## Podziękowania

Inspirowane integracją [Tauron AMIplus](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus) autorstwa [@PiotrMachowski](https://github.com/PiotrMachowski).

Napisane przy pomocy [Claude Code](https://claude.ai/claude-code).

## Prawa autorskie

Logo Enea pochodzi z oficjalnej teczki prasowej Enea S.A.: [media.enea.pl/teczka-prasowa/logotypy](https://media.enea.pl/teczka-prasowa/logotypy). Wszelkie prawa do logotypu należą do Enea S.A.
