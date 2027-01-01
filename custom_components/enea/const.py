"""Constants for the Enea Energy Meter integration."""
from datetime import timedelta
from enum import IntEnum

from homeassistant.const import Platform
from homeassistant.util import dt as dt_util

# ---------------------------------------------------------------------------
# Integration identity
# ---------------------------------------------------------------------------

DOMAIN = "enea"
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.DATE]
DEFAULT_NAME = "Enea"

# ---------------------------------------------------------------------------
# API URLs
# ---------------------------------------------------------------------------

ISSUE_TRACKER_URL = "https://github.com/PanSzelescik/home-assistant-enea/issues"
PORTAL_URL = "https://portalodbiorcy.operator.enea.pl"
BASE_URL = f"{PORTAL_URL}/portalOdbiorcy/api"
URL_LOGIN = f"{BASE_URL}/auth/login"
URL_PPES = f"{BASE_URL}/user/ppes"
URL_PPE_DASHBOARD = f"{BASE_URL}/consumptionDashboard/ppe/{{meter_id}}"

# endpoint /consumption/{meter_id}/{start_date}/{end_date}/{measurement_type}/{resolution}
URL_CONSUMPTION_RANGE = (
    f"{BASE_URL}"
    "/consumption/{meter_id}/{start_date}/{end_date}/{measurement_type}/{resolution}"
)
# The same endpoint with the data source of a prosumer's meter as one more segment —
# Portal Odbiorcy Enea joins the query's values with "/" in this order.
URL_CONSUMPTION_RANGE_DATA_SOURCE = URL_CONSUMPTION_RANGE + "/{data_source}"
# POST z JSON-em {ppes, groups, timeRange, timeStart, timeEnd} — zakładka „Wiadomości”.
URL_NOTIFICATIONS = f"{BASE_URL}/notification/"
# POST bez treści — frontend wysyła go po zamknięciu okna nieprzeczytanej wiadomości.
URL_NOTIFICATION_READ = f"{BASE_URL}/notification/read/{{notification_id}}"
# Strona „Wiadomości” we frontendzie — załącznik wiadomości pobierze tylko zalogowany.
URL_NOTIFICATIONS_PAGE = f"{PORTAL_URL}/portalOdbiorcy/#!/ems/powiadomienia"

# ---------------------------------------------------------------------------
# Config entry keys
# ---------------------------------------------------------------------------

CONF_METER_ID = "meter_id"
CONF_METER_NAME = "meter_name"
CONF_TARIFF = "tariff"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_FETCH_CONSUMPTION = "fetch_consumption"
CONF_FETCH_GENERATION = "fetch_generation"
CONF_FETCH_POWER_CONSUMPTION = "fetch_power_consumption"
CONF_FETCH_POWER_GENERATION = "fetch_power_generation"
# Współczynnik systemu opustów prosumenta: DEFAULT_NET_METERING („none”) albo klucz NET_METERING_RATIOS.
CONF_NET_METERING = "net_metering"
# Set once a prosumer's energy history has been imported from balanced data.
CONF_BALANCED_HISTORY = "balanced_history"
# Statistic keys whose history has been imported; a measurement enabled later gets its own.
CONF_IMPORTED_STATISTICS = "imported_statistics"
# Wiadomości z Portalu Odbiorcy Enea jako powiadomienia HA (opcja licznika).
CONF_NOTIFICATIONS = "notifications"

# ---------------------------------------------------------------------------
# Sensor keys (must match translation files)
# ---------------------------------------------------------------------------

SENSOR_KEY_TARIFF = "tariff"
SENSOR_KEY_CAPACITY = "capacity"
SENSOR_KEY_STATUS = "status"
SENSOR_KEY_ADDRESS = "address"
SENSOR_KEY_READING_DATE = "reading_date"
SENSOR_KEY_METER_MODEL = "meter_model"
SENSOR_KEY_METER_ASSEMBLY = "meter_assembly"
SENSOR_KEY_HAN_WMBUS = "han_wmbus"
SENSOR_KEY_HAN_P1 = "han_p1"
SENSOR_KEY_SWITCH_STATE = "switch_state"
SENSOR_KEY_BILLING_PERIOD_START = "billing_period_start"
SENSOR_KEY_PHASES = "phases"
SENSOR_KEY_STATISTICS_UNTIL = "statistics_until"

BINARY_SENSOR_KEY_TRANSMISSION = "transmission"
BINARY_SENSOR_KEY_HAN_AVAILABLE = "han_available"

# Stany portu HAN (pola wmbusStatus / p1Status z dashboardu PPE) — mapowanie jak w
# ikonkach Portalu Odbiorcy Enea: null/0 = nieaktywny, 1/2/3 jak niżej; gdy licznik
# nie obsługuje portu HAN (hanAvailable = false), Portal Odbiorcy Enea pokazuje osobny
# komunikat.
HAN_STATE_INACTIVE = "inactive"
HAN_STATE_NOT_SUPPORTED = "not_supported"
HAN_STATE_BY_CODE: dict[int, str] = {
    1: "active",
    2: "in_progress",
    3: "waiting_for_meter",
}
HAN_STATES: list[str] = [
    HAN_STATE_INACTIVE,
    *HAN_STATE_BY_CODE.values(),
    HAN_STATE_NOT_SUPPORTED,
]

# Stan członu wykonawczego (przekaźnika zdalnego odłączenia) — pole switchState z
# dashboardu PPE.  Kody odpowiadają klasom CSS ikonki w Portalu Odbiorcy Enea
# (switch-state--off/removed/warning/on); znaczenie słowne jest wywnioskowane z nich.
SWITCH_STATE_BY_CODE: dict[int, str] = {
    0: "off",
    1: "removed",
    2: "warning",
    3: "on",
}

# Liczba faz instalacji — Portal Odbiorcy Enea jej nie podaje, więc jest wnioskowana.
# Najpierw z modelu aktywnego licznika (tylko modele o pewnej liczbie faz), a gdy model
# jest nieznany — z mocy umownej: przyłącze jednofazowe kończy się w praktyce na ok.
# 9,2 kW (40 A × 230 V), więc próg ma zapas.  Niska moc niczego nie przesądza.
PHASES_SINGLE = "single_phase"
PHASES_THREE = "three_phase"
PHASES_BY_METER_MODEL: dict[str, str] = {
    "OTUS1": PHASES_SINGLE,
    "OTUS3": PHASES_THREE,
    "MT174": PHASES_THREE,
    "MT174_ZDALNY": PHASES_THREE,
    "MT174_1T_3F": PHASES_THREE,
    "IE.5-TD1": PHASES_THREE,
    "MT382": PHASES_THREE,
    "AM550-TD2.12": PHASES_THREE,
    "XT211": PHASES_THREE,
    "AM550-ED1.11": PHASES_SINGLE,
    "IE.5-ED1": PHASES_SINGLE,
}
PHASES_THREE_MIN_CAPACITY_KW = 12
PHASES_SOURCE_METER_MODEL = "meter_model"
PHASES_SOURCE_CAPACITY = "contractual_capacity"
PHASES_COUNT: dict[str, int] = {PHASES_SINGLE: 1, PHASES_THREE: 3}

# Repairs — klucze zgłoszeń (muszą pasować do sekcji "issues" w tłumaczeniach)
ISSUE_PHASES_MISMATCH = "phases_mismatch"
ISSUE_BILLING_MONTHS_MISMATCH = "billing_months_mismatch"
ISSUE_ANNUAL_KWH_MISMATCH = "annual_kwh_mismatch"
# enea_prices jest zainstalowana i zna grupę taryfową licznika, ale nie ma dla niej wpisu.
ISSUE_PRICES_NOT_CONFIGURED = "prices_not_configured"
# Klucze wpisu enea_prices, które poprawia przycisk „Napraw” zgłoszeń o niezgodnej instalacji.
ENEA_PRICES_CONF_TARIFF = "tariff"
ENEA_PRICES_CONF_PHASES = "phases"
ENEA_PRICES_CONF_BILLING_MONTHS = "billing_months"
ENEA_PRICES_CONF_ANNUAL_KWH = "annual_kwh"
ISSUE_UNKNOWN_METER_MODEL = "unknown_meter_model"
# Formularz GitHub (.github/ISSUE_TEMPLATE) do zgłoszenia nowego modelu; {lang} = pl / en
ISSUE_TEMPLATE_NEW_METER_MODEL = "new_meter_model_{lang}.yml"

# ---------------------------------------------------------------------------
# Config flow — error and abort reason keys (must match translation files)
# ---------------------------------------------------------------------------

ERROR_INVALID_AUTH = "invalid_auth"
ERROR_CANNOT_CONNECT = "cannot_connect"
ERROR_UNKNOWN = "unknown"
ERROR_AT_LEAST_ONE_FETCH_TYPE = "at_least_one_fetch_type"
ERROR_INTERVAL_TOO_SHORT = "interval_too_short"

ABORT_REAUTH_SUCCESSFUL = "reauth_successful"
ABORT_RECONFIGURE_SUCCESSFUL = "reconfigure_successful"

SERVICE_REFRESH = "refresh"
SERVICE_BACKFILL = "backfill"
# Pola akcji (muszą pasować do services.yaml); device_id to ATTR_DEVICE_ID z HA.
ATTR_START_DATE = "start_date"
ATTR_END_DATE = "end_date"
ATTR_DAYS_BACK = "days_back"
# Błędy akcji (sekcja "exceptions" w tłumaczeniach)
ERROR_END_BEFORE_START = "end_before_start"
# Błędy reauth / reconfigure: konto bez tego licznika
ERROR_METER_NOT_ON_ACCOUNT = "meter_not_on_account"

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

DEFAULT_UPDATE_INTERVAL_DICT: dict[str, int] = {"hours": 3, "minutes": 30, "seconds": 0}
MIN_UPDATE_INTERVAL_MINUTES = 30
DEFAULT_NET_METERING = "none"
METERS_CACHE_TTL = timedelta(minutes=5)
# Limit czasu jednego żądania do Portalu Odbiorcy Enea, z odczytem odpowiedzi.  Bez
# niego obowiązuje domyślne 300 s aiohttp, a zawieszony portal wstrzymuje odświeżenie
# (i setup wpisu).  Zakres 180 dni wraca w ~2 s, 3 lata w ~26 s; najwolniejsze są
# wszystkie wiadomości konta.
REQUEST_TIMEOUT_SECONDS = 120
# Akcja enea.backfill bez parametrów i górna granica days_back.
BACKFILL_DEFAULT_DAYS = 30
BACKFILL_MAX_DAYS_BACK = 365

# ---------------------------------------------------------------------------
# Statistics API — measurement types and resolution
# ---------------------------------------------------------------------------

# measurementId in the dashboard's currentValues and billingWeekData: 1 = active energy
# consumed, 2 = active energy returned, 3–6 = reactive energy, quadrants I–IV.  The
# statistics endpoint numbers its measurement types differently (MeasurementType).
MEASUREMENT_ID_CONSUMPTION = 1
MEASUREMENT_ID_GENERATION = 2

class MeasurementType(IntEnum):
    """API measurement type identifiers."""

    ENERGY_CONSUMED = 1
    ENERGY_RETURNED = 5
    POWER_CONSUMED = 4
    POWER_RETURNED = 9


class Resolution(IntEnum):
    """API resolution codes (1 = 15-minute slots, 2 = 60-minute slots)."""

    MIN_15 = 1
    MIN_60 = 2


class DataSource(IntEnum):
    """Data source of a prosumer's meter — "Dane przed / po bilansowaniu" in the portal."""

    BEFORE_BALANCING = 1
    AFTER_BALANCING = 2


# PPE type (field "type" of /user/ppes and of the dashboard) of a prosumer, whose
# invoice is settled from the balanced data.  Portal Odbiorcy Enea offers that data
# only for energy; for power it falls back to the data before balancing.
PPE_TYPE_PROSUMER = 2
BALANCED_MEASUREMENT_TYPES = frozenset(
    {MeasurementType.ENERGY_CONSUMED, MeasurementType.ENERGY_RETURNED}
)

BACKFILL_MAX_CONSECUTIVE_EMPTY = 7  # stop after this many consecutive days with no data
RANGE_FETCH_CHUNK_DAYS = 180  # max days per single range request (~6 months)
MISSING_DAY_GRACE_DAYS = 3  # days to keep waiting for a late day before zero-filling it
# Okna (w dniach wstecz), w których write_cumulative_series szuka ostatniego wpisu serii
# sprzed nadpisywanego zakresu; po nich — całość, bez dolnej granicy.
ANCHOR_SEARCH_WINDOWS_DAYS = (2, 30, 365)

EPOCH = dt_util.utc_from_timestamp(0)
"""Lower bound for a statistics lookup that must not miss anything, however old."""

STAT_KEY_ENERGY_CONSUMED = "energy_consumed"
STAT_KEY_ENERGY_RETURNED = "energy_returned"
STAT_KEY_POWER_CONSUMED = "power_consumed"
STAT_KEY_POWER_RETURNED = "power_returned"

STAT_NAME_BY_KEY: dict[str, str] = {
    STAT_KEY_ENERGY_CONSUMED: "Energia pobrana",
    STAT_KEY_ENERGY_RETURNED: "Energia oddana",
    STAT_KEY_POWER_CONSUMED: "Moc pobrana",
    STAT_KEY_POWER_RETURNED: "Moc oddana",
}

# ---------------------------------------------------------------------------
# Costs (optional — requires enea_prices integration with matching tariff)
# ---------------------------------------------------------------------------

ENEA_PRICES_DOMAIN = "enea_prices"

# Grupy taryfowe, które Portal Odbiorcy Enea nazywa inaczej niż faktura i enea_prices
# (klucz po casefold): G12sezON podaje jako „G12sez” (issue #6 w enea_prices).
TARIFF_GROUP_ALIASES: dict[str, str] = {
    "g12sez": "G12sezON",
}

UNIT_COST = "PLN"

VAT_RATE = 0.23

# Ceny, po których policzono koszty każdego dnia (skrót per dzień, per wpis licznika).
# Zmiana cen w enea_prices dla dni już policzonych – np. ceny z umowy z datą wsteczną –
# każe przeliczyć koszty od pierwszego dnia, którego skrót się nie zgadza.
COST_PRICES_STORAGE_KEY = f"{DOMAIN}.cost_prices"
COST_PRICES_STORAGE_VERSION = 1

# Strefa z enea_prices → nazwa strefy w statystykach kosztów i atrybutach rachunku.
# Nazwa jest częścią statistic_id kosztów: zmiana odcięłaby zapisaną historię kosztów.
COST_ZONE_DISPLAY: dict[str, str] = {
    "day": "Dzień",
    "night": "Noc",
    "peak": "Szczyt",
    "off_peak": "Poza szczytem",
    # G12sezON i G13active (od 2026), skrócone nazwy stref z enea.pl.
    "recommended_use": "Zalecany pobór",
    "remaining": "Pozostałe godziny",
    "recommended_limit": "Zalecane ograniczenie",
    # C11: godziny, w których naliczana jest opłata mocowa od kWh (dni robocze 7–22).
    "capacity_hours": "Godziny opłaty mocowej",
}

# System opustów (prosumenci przyłączeni do 31.03.2022, art. 4 ustawy o OZE): z każdej kWh
# oddanej do sieci można odebrać bez opłat za energię i zmiennych opłat dystrybucyjnych
# 0,8 kWh (mikroinstalacja do 10 kW) albo 0,7 kWh (powyżej 10 kW).  Opcja licznika
# prosumenta; DEFAULT_NET_METERING („none”) to brak opustów, np. net-billing.
NET_METERING_RATIOS: dict[str, float] = {
    "0_8": 0.8,
    "0_7": 0.7,
}

# Bill estimate entity keys
BILL_KEY_PREV_READING = "bill_prev_reading"
BILL_KEY_LAST_READING = "bill_last_reading"
BILL_KEY_PREVIOUS = "bill_previous"
BILL_KEY_CURRENT = "bill_current"

# billingWeekData z dashboardu PPE przeplata segmenty dzienne z segmentami obejmującymi
# cały okres rozliczeniowy; początek tych drugich to granica okresu na fakturze.  Próg
# odróżnia je od segmentów dziennych także w dniu zmiany czasu (doba 25 h).
BILLING_PERIOD_MIN_SEGMENT = timedelta(days=2)

# ---------------------------------------------------------------------------
# Installation — the enea_prices settings worked out from the meter data
# ---------------------------------------------------------------------------

# Długości okresu rozliczeniowego, dla których taryfa ma stawkę abonamentową (miesiące).
BILLING_PERIOD_MONTHS = (1, 2, 6, 12)
AVERAGE_MONTH_DAYS = 30.44
# O ile dni odstęp dwóch granic może odbiegać od pełnej liczby miesięcy, żeby uznać go za
# okres rozliczeniowy — odczyt bywa przesunięty o kilka dni.  Granice z billingWeekData
# wyznacza też np. zmiana umowy albo grupy taryfowej: u prosumenta zmiana G11 → G12W
# i początek roku dały odstęp 20 dni, który zaokrąglony wyglądał na okres miesięczny.
BILLING_PERIOD_TOLERANCE_DAYS = 7
# Przedziały rocznego zużycia opłaty mocowej (pkt 3.1.29 taryfy Enea Operator, art. 89b
# ust. 3 ustawy o rynku mocy): poniżej 500, od 500 do 1200, powyżej 1200 do 2800,
# powyżej 2800 kWh.  Tu górne granice trzech pierwszych (druga i trzecia włącznie).
CAPACITY_BRACKET_LIMITS_KWH = (500, 1200, 2800)
CAPACITY_BRACKET_LABELS = ("< 500 kWh", "500–1200 kWh", "1200–2800 kWh", "> 2800 kWh")
# Skąd wzięto wartość — raport diagnostyczny i (dalej) teksty podpowiedzi.
INSTALLATION_SOURCE_BILLING_PERIODS = "billing_periods"
INSTALLATION_SOURCE_READING_DATES = "reading_dates"
INSTALLATION_SOURCE_LAST_365_DAYS = "last_365_days"
# Odczyt doliczony od ostatniej granicy z billingWeekData co długość okresu — okno
# portalu kończy się wcześniej niż dziś, więc ostatniego odczytu zwykle nie pokazuje.
INSTALLATION_SOURCE_BILLING_CYCLE = "billing_cycle"
# Nowe przyłącze: statystyki zaczynają się razem z licznikiem — najwyżej tyle dni po
# montażu (pierwsze dni portal bywa publikuje z opóźnieniem).
NEW_CONNECTION_STATISTICS_SLACK = timedelta(days=7)

# ---------------------------------------------------------------------------
# Notifications — the "Wiadomości" of the Portal Odbiorcy Enea
# ---------------------------------------------------------------------------


class NotificationTimeRange(IntEnum):
    """Period of the notification query, as the tabs of the portal's messages page.

    DAY, WEEK, MONTH and YEAR start at timeStart; ALL takes no dates and
    CUSTOM takes both (timeEnd inclusive).
    """

    DAY = 1
    WEEK = 2
    MONTH = 3
    YEAR = 4
    ALL = 5
    CUSTOM = 6


# Obok ID liczników — wiadomości do wszystkich odbiorców (np. przerwa techniczna portalu).
NOTIFICATION_ALL_PPES = -1
# Liczniki jednego konta pytają o wiadomości wspólnie; odświeżenie kolejnego licznika
# w tym czasie nie wysyła drugiego zapytania (przy setupie wszystkie odświeżają się naraz).
NOTIFICATIONS_MIN_INTERVAL = timedelta(minutes=10)
# Wiadomości bez daty ważności starsze niż tyle nie trafiają do powiadomień HA — przy
# pierwszym pobraniu całej historii nieprzeczytane sprzed lat byłyby tylko spamem.
NOTIFICATION_MAX_AGE = timedelta(days=30)
# ID wiadomości już widzianych, ostatni sprawdzony dzień i sprawdzane liczniki, per konto
# (klucz ze skrótu loginu — sam login to adres e-mail).
NOTIFICATIONS_STORAGE_KEY = f"{DOMAIN}.notifications"
NOTIFICATIONS_STORAGE_VERSION = 1
# ID powiadomienia HA: wiadomość do wszystkich odbiorców ma jedno ID, także gdy liczniki
# są na różnych kontach — HA pokaże ją raz.
NOTIFICATION_ID = f"{DOMAIN}_notification_{{id}}"
