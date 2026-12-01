"""DataUpdateCoordinator for the Enea integration."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.recorder.statistics import get_last_statistics
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.recorder import get_instance
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .billing import BillEstimate, async_estimate_bill, find_prices_config
from .connector import (
    EneaApiClient,
    EneaApiError,
    EneaAuthError,
    agreement_tariffs,
    get_active_meter,
    mask_ppe,
    masked_traceback,
    tariff_group_name,
)
from .const import (
    BACKFILL_MAX_CONSECUTIVE_EMPTY,
    BALANCED_MEASUREMENT_TYPES,
    BILL_KEY_CURRENT,
    BILL_KEY_PREVIOUS,
    CONF_BALANCED_HISTORY,
    CONF_IMPORTED_STATISTICS,
    COST_PRICES_STORAGE_KEY,
    COST_PRICES_STORAGE_VERSION,
    DOMAIN,
    MISSING_DAY_GRACE_DAYS,
    PPE_TYPE_PROSUMER,
    RANGE_FETCH_CHUNK_DAYS,
    STAT_KEY_ENERGY_CONSUMED,
    STAT_KEY_ENERGY_RETURNED,
    STAT_KEY_POWER_CONSUMED,
    STAT_KEY_POWER_RETURNED,
    STAT_NAME_BY_KEY,
    DataSource,
    MeasurementType,
    Resolution,
)
from .costs import (
    PriceSignatureCache,
    async_cost_days_missing,
    async_get_cost_latest_date,
    async_insert_cost_statistics,
    find_tariff_group,
    find_tariff_history,
    first_repriced_day,
)
from .installation import DetectedInstallation, async_detect_installation
from .issues import (
    async_update_installation_issues,
    async_update_issues,
    async_update_prices_setup_issue,
)
from .notifications import EneaNotifications
from .parsing import assemble_days
from .statistics import async_insert_historical_statistics, get_statistic_id

_LOGGER = logging.getLogger(__name__)


class EneaUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator that fetches meter data and injects historical statistics."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        client: EneaApiClient,
        meter_id: int,
        meter_code: str,
        update_interval: timedelta,
        fetch_consumption: bool = True,
        fetch_generation: bool = True,
        fetch_power_consumption: bool = False,
        fetch_power_generation: bool = False,
        net_metering_ratio: float | None = None,
        notifications: EneaNotifications | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=update_interval,
        )
        # Identifies the meter in repair issue ids — unlike the PPE number or the
        # portal's meter id it says nothing about the customer.
        self._entry_id = config_entry.entry_id
        self.client = client
        self.meter_id = meter_id
        self._meter_code = meter_code
        self._fetch_consumption = fetch_consumption
        self._fetch_generation = fetch_generation
        self._fetch_power_consumption = fetch_power_consumption
        self._fetch_power_generation = fetch_power_generation
        self._tariff_name: str | None = None
        # A prosumer's energy is fetched after balancing, as the invoice settles it.
        self._prosumer = False
        # The prosumer's net-metering ratio (0.8/0.7) from the options; None without.
        self._net_metering_ratio = net_metering_ratio
        self._assembly_datetime: datetime | None = None
        self._backfill_task: asyncio.Task[None] | None = None
        # One writer of the statistics at a time.  Every write counts its running
        # total on from what a database read returns, so a refresh, the import in
        # the background and the enea.backfill action interleaving would each
        # count on from a total the other is about to change.
        self._statistics_lock = asyncio.Lock()
        # The task swallows its own failure (it only logs it), so the error is kept
        # here for the diagnostics report.
        self._backfill_error: str | None = None
        # Last day the cost catch-up got an answer from the portal for; see
        # _async_inject_missing_costs.
        self._cost_checked_until: date | None = None
        # Fingerprints of the prices each costed day was computed at, by ISO date;
        # see _async_reprice_costs.  Loaded on first use, None when never stored.
        self._cost_prices_store: Store[dict[str, Any]] = Store(
            hass,
            COST_PRICES_STORAGE_VERSION,
            f"{COST_PRICES_STORAGE_KEY}.{config_entry.entry_id}",
        )
        self._cost_prices: dict[str, str] | None = None
        # The tariff's fingerprints, compared on every refresh; see _async_reprice_costs.
        self._price_signatures = PriceSignatureCache()
        self._cost_prices_loaded = False
        # A refused re-pricing fetch is refused on every refresh, so it is not
        # tried again before the entry is next set up.
        self._cost_reprice_failed = False
        # For the diagnostics report: where the last re-pricing started.
        self._costs_repriced_from: date | None = None
        # Newest day covered by the energy/power statistics, refreshed every update.
        self.statistics_until: date | None = None
        # The statistics and messages steps of a refresh made during startup wait
        # for Home Assistant to start; this keeps them from being scheduled more
        # than once.
        self._deferred_after_start = False
        # For the diagnostics report: when the statistics step last ran, the error
        # it swallowed (it only logs it) and the days stored as zero consumption
        # because the portal never published them — all since the last restart.
        self._statistics_last_run: datetime | None = None
        self._statistics_error: str | None = None
        self._zero_filled_days: set[date] = set()
        self.bill_prev_reading: date | None = None
        self.bill_last_reading: date | None = None
        self.bill_estimates: dict[str, BillEstimate | None] = {
            BILL_KEY_PREVIOUS: None,
            BILL_KEY_CURRENT: None,
        }
        # The latest dashboard response.  The statistics step runs inside the
        # refresh, before coordinator.data takes the new response, or after the
        # start, long after it — this holds the newest one for both.
        self._dashboard_data: dict[str, Any] = {}
        # The enea_prices settings worked out from the meter; see installation.py.
        self.detected_installation = DetectedInstallation()
        # The account's portal messages as notifications; None when the option is off.
        self._notifications = notifications

    @property
    def tariff_name(self) -> str | None:
        """Return the tariff group the Portal Odbiorcy Enea reports for the meter."""
        return self._tariff_name

    def _get_measurement_types(self) -> list[tuple[str, MeasurementType]]:
        """Return active (key, measurement_type) pairs based on fetch settings."""
        candidates = [
            (self._fetch_consumption, STAT_KEY_ENERGY_CONSUMED, MeasurementType.ENERGY_CONSUMED),
            (self._fetch_generation, STAT_KEY_ENERGY_RETURNED, MeasurementType.ENERGY_RETURNED),
            (self._fetch_power_consumption, STAT_KEY_POWER_CONSUMED, MeasurementType.POWER_CONSUMED),
            (self._fetch_power_generation, STAT_KEY_POWER_RETURNED, MeasurementType.POWER_RETURNED),
        ]
        return [(key, mtype) for enabled, key, mtype in candidates if enabled]

    def _data_source(self, mtype: MeasurementType) -> DataSource | None:
        """Return the data source to ask for, None for the portal's default.

        A prosumer's invoice is settled from the balanced data, which Portal
        Odbiorcy Enea has for energy only.  Without a data source it serves the
        data before balancing.
        """
        if self._prosumer and mtype in BALANCED_MEASUREMENT_TYPES:
            return DataSource.AFTER_BALANCING
        return None

    @property
    def prosumer(self) -> bool:
        """Return True when the dashboard reports a prosumer's meter."""
        return self._prosumer

    @property
    def _net_metering(self) -> float | None:
        """Return the net-metering ratio in force: only a prosumer's meter has one."""
        return self._net_metering_ratio if self._prosumer else None

    @property
    def _returned_cost_ratio(self) -> float:
        """Return the share of its price a returned kWh is costed at."""
        return self._net_metering if self._net_metering is not None else 1.0

    def _uses_balanced_data(self) -> bool:
        """Return True when at least one fetched series comes from balanced data."""
        return any(self._data_source(mtype) for _, mtype in self._get_measurement_types())

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch meter data from the API."""
        try:
            data = await self.client.get_ppe_dashboard(self.meter_id)
        except EneaAuthError as err:
            raise ConfigEntryAuthFailed("Invalid credentials") from err
        except EneaApiError as err:
            raise UpdateFailed(f"Error fetching Enea data: {err}") from err

        self._tariff_name = tariff_group_name(data.get("tariffGroupName")) or None
        self._prosumer = data.get("type") == PPE_TYPE_PROSUMER
        self._dashboard_data = data

        # Determine assembly date of the currently active meter (no disassemblyDate).
        # Used as a lower bound when fetching statistics — avoids importing all-zero
        # data from the old meter for days after the new meter was installed.
        # Reset first so stale values don't persist if the field is absent.
        self._assembly_datetime = None
        active_meter = get_active_meter(data)
        if active_meter and active_meter.get("assemblyDate"):
            self._assembly_datetime = (
                dt_util.utc_from_timestamp(active_meter["assemblyDate"] / 1000)
                .astimezone(dt_util.DEFAULT_TIME_ZONE)
            )

        # The statistics step waits for the recorder to commit its own writes, but the
        # recorder thread only starts committing once Home Assistant has started.  The
        # first refresh runs inside this integration's setup, which startup waits for,
        # so waiting there would deadlock — during startup the step is deferred until
        # Home Assistant has started.  So are the messages: the first check fetches
        # all of them, which the portal takes its time over.
        if self.hass.state is CoreState.running:
            await self._async_update_statistics()
            if self._notifications is not None:
                await self._notifications.async_update()
        elif not self._deferred_after_start:
            self._deferred_after_start = True
            unsub = async_at_started(self.hass, self._async_update_after_start)
            if self.config_entry is not None:
                self.config_entry.async_on_unload(unsub)

        async_update_issues(self.hass, self._entry_id, self._meter_code, data)

        return data

    async def _async_update_statistics(self) -> None:
        """Inject missing statistics, then read back the statistics date and the bills.

        Must only run once Home Assistant has started — see _async_update_data.
        """
        self._statistics_last_run = dt_util.now()
        self._statistics_error = None
        # Inject historical statistics — errors are non-fatal (dashboard data stays valid).
        try:
            # The import in the background holds the lock for as long as it runs
            # and writes every day up to yesterday itself, so it is not waited for.
            if not self._backfill_running:
                async with self._statistics_lock:
                    await self._async_fetch_and_inject_stats()
        except Exception as err:  # noqa: BLE001 - logged with its masked traceback
            self._statistics_error = mask_ppe(f"{type(err).__name__}: {err}")
            _LOGGER.warning("Failed to update historical statistics: %s", masked_traceback(err))

        # async_add_external_statistics is non-blocking — it only queues writes in the
        # recorder thread.  Waiting here ensures those writes are committed to the DB
        # before they are read back below, so the statistics date and the bill update
        # in the same refresh cycle that brought in new data (not only in the next
        # one ~3.5 h later).
        await get_instance(self.hass).async_block_till_done()
        try:
            self.statistics_until = await self._async_latest_statistics_date()
        except Exception as err:  # noqa: BLE001 - logged with its masked traceback
            self._statistics_error = mask_ppe(f"{type(err).__name__}: {err}")
            _LOGGER.warning("Failed to read the latest statistics date: %s", masked_traceback(err))

        # Here rather than with the dashboard data: the yearly consumption is read
        # from the statistics just brought up to date.
        try:
            self.detected_installation = await async_detect_installation(
                self.hass,
                self._meter_code,
                self._dashboard_data,
                self.bill_prev_reading,
                self.bill_last_reading,
                self.statistics_until,
            )
        except Exception as err:  # noqa: BLE001 - logged with its masked traceback
            _LOGGER.warning("Failed to work out the installation: %s", masked_traceback(err))
        async_update_installation_issues(
            self.hass,
            self._entry_id,
            self._meter_code,
            self._tariff_name,
            self._dashboard_data,
            self.detected_installation,
        )
        try:
            await async_update_prices_setup_issue(
                self.hass, self._entry_id, self._meter_code, self._tariff_name
            )
        except Exception as err:  # noqa: BLE001 - logged with its masked traceback
            _LOGGER.warning("Failed to check the enea_prices setup: %s", masked_traceback(err))

        # Recompute bill estimates if reading dates are configured (new stats may have arrived).
        if self.bill_prev_reading is not None or self.bill_last_reading is not None:
            await self.async_recompute_bills()

    async def _async_update_after_start(self, _hass: HomeAssistant) -> None:
        """Run the steps deferred during startup and refresh the entities."""
        self._deferred_after_start = False
        await self._async_update_statistics()
        self.async_update_listeners()
        if self._notifications is not None:
            await self._notifications.async_update()

    # ------------------------------------------------------------------
    # Statistics helpers
    # ------------------------------------------------------------------

    async def _async_latest_statistics_date(
        self, keys: list[str] | None = None
    ) -> date | None:
        """Return the local date of the newest hour across the active statistic series.

        keys narrows the series looked at; by default all active ones.  None
        when no series has any statistics yet.
        """
        latest = await self._async_latest_statistics_dates(keys)
        return max((day for day in latest.values() if day is not None), default=None)

    async def _async_latest_statistics_dates(
        self, keys: list[str] | None = None
    ) -> dict[str, date | None]:
        """Return the local date of the newest hour of each statistic series, by key.

        keys narrows the series looked at; by default all active ones.  All
        series are queried in parallel to avoid sequential executor
        round-trips.  A series with no statistics at all maps to None.
        """
        if keys is None:
            keys = [key for key, _ in self._get_measurement_types()]
        keys = [key for key in keys if STAT_NAME_BY_KEY.get(key)]
        stat_ids = [get_statistic_id(self._meter_code, STAT_NAME_BY_KEY[key]) for key in keys]
        last_stats_list = await asyncio.gather(*(
            get_instance(self.hass).async_add_executor_job(
                get_last_statistics, self.hass, 1, sid, True, {"sum", "mean"}
            )
            for sid in stat_ids
        ))

        latest: dict[str, date | None] = {}
        for key, sid, last in zip(keys, stat_ids, last_stats_list, strict=True):
            ts = last[sid][0].get("start") if last.get(sid) else None
            latest[key] = (
                dt_util.utc_from_timestamp(ts).astimezone(dt_util.DEFAULT_TIME_ZONE).date()
                if ts is not None
                else None
            )
        return latest

    async def _async_fetch_and_inject_stats(self) -> None:
        """Determine which days are missing and inject historical statistics."""
        keys_and_types = self._get_measurement_types()
        if not keys_and_types:
            return
        if self._backfill_running:
            # The backfill writes every day up to yesterday itself, energy and costs.
            return

        today = dt_util.now().date()
        yesterday = today - timedelta(days=1)

        latest_by_key = await self._async_latest_statistics_dates()
        # Balanced data may be published later than the data before balancing,
        # which a prosumer's power series still comes from — the newest power
        # hour must not pass for the energy being up to date.
        balanced = {key for key, mtype in keys_and_types if self._data_source(mtype)}
        latest_date = max(
            (
                day
                for key, day in latest_by_key.items()
                if day is not None and (not balanced or key in balanced)
            ),
            default=None,
        )

        reimport = (
            latest_date is not None
            and self._uses_balanced_data()
            and self.config_entry is not None
            and not self.config_entry.data.get(CONF_BALANCED_HISTORY)
        )
        if latest_date is None or reimport:
            # Initial backfill — potentially years of data (slow).  Also run for a
            # prosumer whose history was imported before balanced data was used:
            # re-imported over the old history, every day agrees with the invoice.
            # Scheduled as a background task so the first coordinator refresh
            # returns quickly and sensors become available immediately.
            if reimport:
                _LOGGER.info(
                    "Re-importing the history of meter %s from the balanced data",
                    mask_ppe(self._meter_code),
                )
            self._start_backfill(yesterday)
            return

        # A measurement enabled in the options after the history was imported has
        # no statistics at all: its history is imported in the background like the
        # initial one, for it alone.  The keys already imported are kept in the
        # config entry, so one the portal has nothing for is not tried again on
        # every refresh.  Until the import is done refreshes skip the incremental
        # update below — it would write the same series at the same time.
        imported = set(
            self.config_entry.data.get(CONF_IMPORTED_STATISTICS, ())
            if self.config_entry is not None
            else ()
        )
        missing = [key for key, day in latest_by_key.items() if day is None and key not in imported]
        if missing:
            _LOGGER.info(
                "Importing the history of %s for meter %s",
                ", ".join(missing),
                mask_ppe(self._meter_code),
            )
            self._start_backfill(yesterday, missing)
            return

        if latest_date >= yesterday:
            _LOGGER.debug("Statistics already up to date (last: %s)", latest_date)
            # Energy is current — check costs independently.
            await self._async_inject_missing_costs(yesterday)
            return

        # Costs for the days energy already covers are settled first, and
        # before anything new is written.  Injecting a new day writes its
        # costs too, which alone makes the newest cost statistic reach
        # yesterday — and a meter whose whole history has no costs would
        # look complete from then on.
        try:
            await self._async_inject_missing_costs(latest_date)
        except EneaApiError as err:
            # The catch-up can reach ranges the portal no longer serves,
            # and a refused range is refused on every refresh — so it is
            # best effort and must never veto the energy update below.
            _LOGGER.warning(
                "Cost catch-up failed, continuing with the energy update: %s",
                err,
            )

        # Incremental update: small range — run inline (fast).
        all_days = await self._fetch_days_forward(
            latest_date + timedelta(days=1),
            yesterday,
            zero_fill_stale=True,
            grace_days=MISSING_DAY_GRACE_DAYS,
        )
        if all_days:
            # The catch-up above only queued its writes, and the new day
            # chains its totals from what a database read returns.  Both
            # touch the same cost statistics, so the queue has to be
            # committed first or the new day starts from a stale total and
            # the series steps down where the two writes meet.  Waiting
            # here, after the fetch, lets the recorder drain while the
            # portal round-trip is in flight.
            await get_instance(self.hass).async_block_till_done()
            await self._async_inject_days(all_days)
            _LOGGER.debug("Injected statistics for %d day(s)", len(all_days))
        else:
            _LOGGER.debug(
                "No new statistics available yet (last: %s, waiting for: %s)",
                latest_date,
                yesterday,
            )

    @property
    def _backfill_running(self) -> bool:
        """Return True while the import in the background is under way."""
        return self._backfill_task is not None and not self._backfill_task.done()

    def _start_backfill(self, yesterday: date, keys: list[str] | None = None) -> None:
        """Start the import of the history in the background.

        As a background task of the config entry: Home Assistant cancels it
        when the entry is unloaded and does not wait for it when it stops, which
        a task made with hass.async_create_task would hold up for years of data.
        """
        coro = self._async_do_initial_backfill(yesterday, keys)
        name = f"enea_backfill_{mask_ppe(self._meter_code)}"
        if self.config_entry is not None:
            self._backfill_task = self.config_entry.async_create_background_task(
                self.hass, coro, name
            )
        else:
            self._backfill_task = self.hass.async_create_background_task(coro, name)

    async def _async_inject_days(
        self,
        all_days: list[tuple[date, dict[str, Any]]],
        rewrite: bool = False,
    ) -> None:
        """Inject energy statistics and, if a matching tariff exists, cost statistics.

        Cost statistics are external ("enea:..._koszt_...") and do not require any
        entities to be registered, so injection works during the first refresh or
        background backfill regardless of setup ordering.

        Args:
            all_days: Chronologically sorted list of (date, data_dict) tuples.
            rewrite: Whether the days may have been costed before in other
                zones — see async_insert_cost_statistics.
        """
        if not all_days:
            return
        await async_insert_historical_statistics(self.hass, self._meter_code, all_days)
        tariff = find_tariff_history(self.hass, self._tariff_name, self._dashboard_data)
        if tariff is not None:
            await async_insert_cost_statistics(
                self.hass,
                self._meter_code,
                all_days,
                tariff,
                self._fetch_consumption,
                self._fetch_generation,
                self._returned_cost_ratio,
                rewrite=rewrite,
            )
            await self._async_save_cost_prices(tariff, all_days[0][0], all_days[-1][0])

    async def _async_do_initial_backfill(
        self, yesterday: date, keys: list[str] | None = None
    ) -> None:
        """Fetch all historical data and inject statistics.

        Runs as a background task (started from _async_fetch_and_inject_stats)
        so that the first coordinator refresh does not block while years of data
        are being downloaded.  keys narrows it to some statistics — measurements
        enabled after the history was imported; by default all active ones.

        It records in the config entry which statistics have had their history
        imported, and for a prosumer that the history now comes from balanced
        data, so neither import runs again.  Options changes reload the entry
        through the options flow, not an update listener, so this write does not
        reload it.
        """
        try:
            async with self._statistics_lock:
                all_days = await self._fetch_days_backward(yesterday, keys)
                if all_days:
                    await self._async_inject_days(all_days)
            if all_days:
                self.async_update_listeners()
                _LOGGER.debug(
                    "Initial backfill complete for meter %s: injected %d day(s)",
                    mask_ppe(self._meter_code),
                    len(all_days),
                )
            if self.config_entry is not None:
                done = keys if keys is not None else [k for k, _ in self._get_measurement_types()]
                data = dict(self.config_entry.data)
                data[CONF_IMPORTED_STATISTICS] = sorted(
                    set(data.get(CONF_IMPORTED_STATISTICS, ())) | set(done)
                )
                if self._uses_balanced_data():
                    data[CONF_BALANCED_HISTORY] = True
                self.hass.config_entries.async_update_entry(self.config_entry, data=data)
        except asyncio.CancelledError:
            _LOGGER.debug("Initial backfill cancelled for meter %s", mask_ppe(self._meter_code))
            raise
        except Exception as err:  # noqa: BLE001 - logged with its masked traceback
            self._backfill_error = mask_ppe(str(err))
            _LOGGER.warning(
                "Initial backfill failed for meter %s: %s",
                mask_ppe(self._meter_code),
                masked_traceback(err),
            )

    def diagnostics_state(self) -> dict[str, Any]:
        """Return the internal state worth seeing in a diagnostics report.

        The initial backfill only runs when a meter has no statistics at all,
        so "not_started" after a restart is the normal state.
        """
        task = self._backfill_task
        if task is None:
            backfill = "not_started"
        elif not task.done():
            backfill = "running"
        elif task.cancelled():
            backfill = "cancelled"
        elif self._backfill_error is not None:
            backfill = f"failed: {self._backfill_error}"
        else:
            backfill = "done"

        def iso(value: date | None) -> str | None:
            """Return the value as an ISO string, keeping None."""
            return value.isoformat() if value is not None else None

        return {
            "fetch_types": [key for key, _ in self._get_measurement_types()],
            "balanced_data": self._uses_balanced_data(),
            "net_metering_ratio": self._net_metering,
            "tariff": self._tariff_name,
            # Which group the costs of each agreement's days use, and whether
            # enea_prices has an entry to price them with.
            "tariff_groups": [
                {
                    "from": iso(start),
                    "until": iso(end),
                    "group": group,
                    "priced": find_tariff_group(self.hass, group) is not None,
                }
                for start, end, group in agreement_tariffs(self._dashboard_data)
            ],
            "assembly_datetime": iso(self._assembly_datetime),
            "statistics_until": iso(self.statistics_until),
            "statistics_last_run": iso(self._statistics_last_run),
            "statistics_error": self._statistics_error,
            "zero_filled_days": [iso(day) for day in sorted(self._zero_filled_days)],
            "initial_backfill": backfill,
            "cost_checked_until": iso(self._cost_checked_until),
            "costs_repriced_from": iso(self._costs_repriced_from),
            "notifications": (
                None if self._notifications is None else self._notifications.diagnostics()
            ),
            "bill_prev_reading": iso(self.bill_prev_reading),
            "bill_last_reading": iso(self.bill_last_reading),
            "bill_estimates": {
                key: None if est is None else {
                    "start": iso(est.start),
                    "end": iso(est.end),
                    "months": est.months,
                    "total_netto": est.total_netto,
                    "total": est.total,
                }
                for key, est in self.bill_estimates.items()
            },
        }

    def cancel_backfill(self) -> None:
        """Cancel the background initial-backfill task if it is still running.

        Unloading the entry cancels it by itself, as a background task of the
        entry; this is for stopping the import while the entry stays loaded.
        """
        if self._backfill_task is not None and not self._backfill_task.done():
            self._backfill_task.cancel()
            _LOGGER.debug("Cancelled initial backfill for meter %s", mask_ppe(self._meter_code))

    async def _async_inject_missing_costs(self, up_to: date) -> None:
        """Inject cost statistics for days not yet covered, independently of energy.

        up_to is the last day worth looking at, which is the last day the energy
        statistics reach rather than yesterday: a day with no energy has nothing
        to price anyway, and asking the portal for it again would repeat a fetch
        that has just come back empty.

        async_cost_days_missing works out which days are left to compute; this
        fetches and injects them.  Cost statistics are external, so this needs no
        entities and there is no separate post-setup pass.
        """
        if not (self._fetch_consumption or self._fetch_generation):
            # Costs are derived from energy data; nothing to do in power-only mode.
            return
        if self._backfill_running:
            # Initial backfill still running; it injects costs (energy + cost) itself.
            return
        tariff = find_tariff_history(self.hass, self._tariff_name, self._dashboard_data)
        if tariff is None:
            return

        if not self._cost_reprice_failed:
            try:
                await self._async_reprice_costs(tariff)
            except EneaApiError as err:
                # Best effort, like the catch-up below: it must not keep the
                # missing days from being costed.
                self._cost_reprice_failed = True
                _LOGGER.warning(
                    "Recomputing costs at changed prices failed; it is tried "
                    "again once the entry is reloaded: %s",
                    err,
                )

        missing = await async_cost_days_missing(
            self.hass, self._meter_code, tariff,
            self._fetch_consumption, self._fetch_generation, up_to,
            self._assembly_datetime.date() if self._assembly_datetime else None,
            checked_until=self._cost_checked_until,
        )
        if missing is None:
            _LOGGER.debug("No days left to compute costs for")
            return

        start, end = missing
        days = await self._fetch_days_forward(
            start, end, zero_fill_stale=True, grace_days=MISSING_DAY_GRACE_DAYS
        )
        if days:
            await async_insert_cost_statistics(
                self.hass,
                self._meter_code,
                days,
                tariff,
                self._fetch_consumption,
                self._fetch_generation,
                self._returned_cost_ratio,
            )
            _LOGGER.debug("Injected cost statistics for %d day(s)", len(days))
        # Remember the last day the portal answered.  A meter whose every
        # direction reads zero never grows a cost series to record progress
        # in, and without this it would be fetched from the assembly date
        # again on every refresh.  Days the fetch skipped as too fresh stay
        # unanswered and are asked for again; a restart forgets this and
        # re-checks once.  Moved only now, once the write above has landed —
        # a marker past a failed write would hide the unwritten range until
        # the next restart.
        answered = max((day for day, _ in days), default=None)
        if answered is not None:
            self._cost_checked_until = answered
            await self._async_save_cost_prices(tariff, start, answered)

    async def _async_reprice_costs(self, tariff: Any) -> None:
        """Compute again the costs of days already costed at prices the tariff no longer has.

        The prices enea_prices hands out can change for days costed long ago: a
        contract entered with a start in the past, a renewed offer dated back, a
        corrected tariff table, an earlier tariff group's entry added (or the
        agreements first taken into account).  The catch-up only ever looks past the newest
        cost, so those days would keep the old prices for good.

        Every costed day's prices are remembered as a fingerprint (see
        price_signatures).  From the first day whose fingerprint no longer
        matches the tariff, the costs up to the newest one are computed again.
        write_cumulative_series counts a rewritten range on from the total
        before it, so the series stays continuous across the boundary.

        Costs stored before fingerprints were kept have none.  Their prices
        cannot be known, so the first check takes them as they are and records
        the tariff's prices for them, rather than downloading the meter's whole
        history to recompute costs that are most likely right.
        """
        latest = await async_get_cost_latest_date(
            self.hass, self._meter_code, tariff,
            self._fetch_consumption, self._fetch_generation,
        )
        first = min((period.valid_from for period in tariff.periods), default=None)
        if latest is None or first is None:
            return
        if self._assembly_datetime is not None:
            first = max(first, self._assembly_datetime.date())
        if first > latest:
            return

        stored = await self._async_load_cost_prices()
        if stored is None:
            await self._async_save_cost_prices(tariff, first, latest)
            return
        start = first_repriced_day(
            stored,
            self._price_signatures.get(tariff, first, latest, self._returned_cost_ratio),
            first,
            latest,
        )
        if start is None:
            return

        _LOGGER.info(
            "Prices changed for days already costed; recomputing the costs of "
            "meter %s from %s to %s",
            mask_ppe(self._meter_code),
            start,
            latest,
        )
        days = await self._fetch_days_forward(
            start, latest, zero_fill_stale=True, grace_days=MISSING_DAY_GRACE_DAYS
        )
        if days:
            await async_insert_cost_statistics(
                self.hass,
                self._meter_code,
                days,
                tariff,
                self._fetch_consumption,
                self._fetch_generation,
                self._returned_cost_ratio,
                rewrite=True,
            )
            # The catch-up that follows counts on from the newest cost total,
            # which the rewrite above may have moved, so it has to be committed
            # before that total is read back.
            await get_instance(self.hass).async_block_till_done()
        # Recorded for the whole range, days the portal left out included: they
        # have nothing to cost, and asking again would only repeat the fetch.
        await self._async_save_cost_prices(tariff, start, latest)
        self._costs_repriced_from = start

    async def _async_load_cost_prices(self) -> dict[str, str] | None:
        """Return the stored price fingerprints, None when none were ever stored."""
        if not self._cost_prices_loaded:
            data = await self._cost_prices_store.async_load()
            self._cost_prices = dict(data["days"]) if data else None
            self._cost_prices_loaded = True
        return self._cost_prices

    async def _async_save_cost_prices(self, tariff: Any, first: date, last: date) -> None:
        """Remember the prices the costs from first to last have just been computed at."""
        prices = dict(await self._async_load_cost_prices() or {})
        day = first
        while day <= last:
            prices.pop(day.isoformat(), None)
            day += timedelta(days=1)
        prices.update(self._price_signatures.get(tariff, first, last, self._returned_cost_ratio))
        self._cost_prices = prices
        await self._cost_prices_store.async_save({"days": prices})

    async def _fetch_range(
        self,
        start_date: date,
        end_date: date,
        zero_fill_stale: bool = False,
        grace_days: int = 0,
        skip_leading_gaps: bool = False,
        keys: Collection[str] | None = None,
    ) -> list[tuple[date, dict[str, Any]]]:
        """Fetch all measurement types for a date range in parallel.

        Issues one request per active measurement type simultaneously and hands
        the responses to assemble_days (parsing.py), which splits them into
        days, merges the measurement types and decides what happens to days
        without data and to hours before the meter's assembly — see there for
        zero_fill_stale, grace_days and skip_leading_gaps.  A day still missing
        within grace_days may simply not be published yet; the meter usually
        sends the previous day between midnight and 06:00.

        Args:
            start_date: First date to fetch (inclusive); clamped to assembly date.
            end_date: Last date to fetch (inclusive).
            zero_fill_stale: Whether to zero-fill days confirmed missing.
            grace_days: How many days a day may stay missing before it is
                considered permanently absent (only used when zero_fill_stale).
            skip_leading_gaps: Whether the range may start before the history.
            keys: The statistic keys to fetch; by default every active one.

        Returns:
            Chronologically sorted list of (date, day_data) tuples where day_data
            maps stat key → single-day API response dict.
        """
        keys_and_types = [
            (key, mtype)
            for key, mtype in self._get_measurement_types()
            if keys is None or key in keys
        ]
        if not keys_and_types:
            return []

        if self._assembly_datetime is not None:
            start_date = max(start_date, self._assembly_datetime.date())

        if start_date > end_date:
            return []

        results = await asyncio.gather(
            *(
                self.client.get_consumption_data_range(
                    self.meter_id,
                    start_date,
                    end_date,
                    mtype,
                    Resolution.MIN_60,
                    self._data_source(mtype),
                )
                for _, mtype in keys_and_types
            ),
            return_exceptions=True,
        )

        responses: dict[str, dict[str, Any]] = {}
        first_exc: BaseException | None = None
        for (key, mtype), result in zip(keys_and_types, results, strict=True):
            if isinstance(result, BaseException):
                if isinstance(result, asyncio.CancelledError):
                    raise result  # propagate cancellation so shutdown/reload can proceed
                _LOGGER.warning(
                    "Range stats request failed for key=%s type=%d (%s–%s): %s",
                    key, mtype, start_date, end_date, result,
                )
                if first_exc is None:
                    first_exc = result
            else:
                responses[key] = result

        if not responses:
            # All measurement-type requests failed — propagate to the caller.
            if first_exc is not None:
                raise first_exc
            raise EneaApiError("All range requests failed")

        all_days, zero_filled = assemble_days(
            responses,
            today=dt_util.now().date(),
            assembly=self._assembly_datetime,
            zero_fill_stale=zero_fill_stale,
            grace_days=grace_days,
            skip_leading_gaps=skip_leading_gaps,
        )

        if zero_filled:
            # One line per fetch: a portal outage or a long backfill would
            # otherwise log every day separately.
            _LOGGER.info(
                "Portal Odbiorcy Enea published no data for %d day(s) from %s to %s "
                "(meter %s) within %d day(s); storing them as zero consumption. The "
                "enea.backfill action re-fetches them if the data appears later",
                len(zero_filled),
                zero_filled[0],
                zero_filled[-1],
                mask_ppe(self._meter_code),
                grace_days,
            )
            self._zero_filled_days.update(zero_filled)

        return all_days

    async def _fetch_days_forward(
        self,
        start_date: date,
        end_date: date,
        zero_fill_stale: bool = False,
        grace_days: int = 0,
        skip_leading_gaps: bool = False,
        keys: Collection[str] | None = None,
    ) -> list[tuple[date, dict[str, Any]]]:
        """Fetch days chronologically from start_date to end_date (inclusive).

        Splits the range into chunks of RANGE_FETCH_CHUNK_DAYS and fetches each
        chunk via _fetch_range (2-4 parallel requests per chunk).  Chunks are
        processed sequentially to avoid overloading the API.

        Skips days before the assembly date of the current meter.  On the assembly
        day itself, early-hour slots (before the assembly hour) are stripped by
        strip_pre_assembly_slots (parsing.py) unless the previous meter left real
        readings there.

        zero_fill_stale/grace_days/skip_leading_gaps/keys are forwarded to
        _fetch_range — see there.  Leading gaps are skipped only until a chunk
        brings the first day with data.
        """
        # Assembly-date clamp is also applied inside _fetch_range; repeating it
        # here avoids allocating empty chunks before the assembly date.
        if self._assembly_datetime is not None:
            start_date = max(start_date, self._assembly_datetime.date())

        all_days: list[tuple[date, dict[str, Any]]] = []
        chunk_start = start_date
        while chunk_start <= end_date:
            chunk_end = min(
                chunk_start + timedelta(days=RANGE_FETCH_CHUNK_DAYS - 1),
                end_date,
            )
            chunk_days = await self._fetch_range(
                chunk_start, chunk_end, zero_fill_stale, grace_days, skip_leading_gaps, keys=keys
            )
            if chunk_days:
                skip_leading_gaps = False
            all_days.extend(chunk_days)
            chunk_start = chunk_end + timedelta(days=1)

        return all_days

    async def _fetch_days_backward(
        self, end_date: date, keys: Collection[str] | None = None
    ) -> list[tuple[date, dict[str, Any]]]:
        """Fetch days backward from end_date; stop when data runs out.

        When the assembly date is known, delegates to _fetch_days_forward because
        the exact start is known — though not where the portal's data begins,
        so the days before the first one with data are skipped, not zero-filled.
        When the assembly date is unknown, fetches
        RANGE_FETCH_CHUNK_DAYS-sized chunks going backward and stops after
        BACKFILL_MAX_CONSECUTIVE_EMPTY consecutive days with no data at the
        start (oldest end) of a chunk.

        keys narrows the fetch to some statistics; by default all active ones.

        Returns days in chronological (ascending) order.
        """
        if self._assembly_datetime is not None:
            _LOGGER.debug(
                "Assembly date known (%s) — fetching forward from assembly date",
                self._assembly_datetime.date(),
            )
            return await self._fetch_days_forward(
                self._assembly_datetime.date(),
                end_date,
                zero_fill_stale=True,
                grace_days=MISSING_DAY_GRACE_DAYS,
                skip_leading_gaps=True,
                keys=keys,
            )

        # Collect chunks newest-first, flatten in reverse at the end — avoids
        # O(n²) copies that would result from prepending to all_days each iteration.
        chunks: list[list[tuple[date, dict[str, Any]]]] = []
        chunk_end = end_date
        while True:
            chunk_start = chunk_end - timedelta(days=RANGE_FETCH_CHUNK_DAYS - 1)
            chunk_days = await self._fetch_range(chunk_start, chunk_end, keys=keys)

            if chunk_days:
                chunks.append(chunk_days)

                # Check if the oldest BACKFILL_MAX_CONSECUTIVE_EMPTY days of this
                # chunk were all empty — if so, data has run out.
                days_in_chunk = {d for d, _ in chunk_days}
                consecutive_empty = 0
                check_day = chunk_start
                while check_day <= chunk_end:
                    if check_day not in days_in_chunk:
                        consecutive_empty += 1
                        if consecutive_empty >= BACKFILL_MAX_CONSECUTIVE_EMPTY:
                            _LOGGER.debug(
                                "Stopping backfill: %d consecutive empty days "
                                "at start of chunk (reached %s)",
                                consecutive_empty,
                                chunk_start,
                            )
                            return [day for chunk in reversed(chunks) for day in chunk]
                    else:
                        break
                    check_day += timedelta(days=1)
            else:
                _LOGGER.debug(
                    "Stopping backfill: no data in chunk %s – %s",
                    chunk_start,
                    chunk_end,
                )
                break

            chunk_end = chunk_start - timedelta(days=1)

        return [day for chunk in reversed(chunks) for day in chunk]

    async def async_backfill(self, start_date: date, end_date: date) -> int:
        """Fetch and inject statistics for a custom date range.

        Days missing for longer than MISSING_DAY_GRACE_DAYS are zero-filled
        rather than skipped (see _fetch_range) — running this again for the
        same range later always re-fetches from the API and overwrites any
        zero-filled day if real data has since appeared.

        Costs of the range are written anew, taking an hour's old cost out of a
        zone it no longer belongs to, so this also corrects costs computed
        before the price fingerprints existed.

        Returns the number of days for which data was found and injected.
        """
        async with self._statistics_lock:
            # A refresh may have queued writes just before; the totals this
            # counts on from have to be in the database first.
            await get_instance(self.hass).async_block_till_done()
            all_days = await self._fetch_days_forward(
                start_date, end_date, zero_fill_stale=True, grace_days=MISSING_DAY_GRACE_DAYS
            )
            if all_days:
                await self._async_inject_days(all_days, rewrite=True)
        if all_days:
            self.async_update_listeners()
            _LOGGER.info(
                "Backfill injected %d day(s) for meter %s (%s – %s)",
                len(all_days),
                mask_ppe(self._meter_code),
                start_date,
                end_date,
            )
        return len(all_days)

    async def async_recompute_bills(self) -> None:
        """Recompute bill estimates for both reading periods and notify listeners.

        Previous period: (bill_prev_reading, bill_last_reading].
        Current period:  (bill_last_reading, yesterday].

        Sets the corresponding entry in bill_estimates to None when a period
        is empty, dates are missing, or statistics are unavailable.  Prices
        follow the agreements, like the costs: a period under an earlier tariff
        group is priced by that group's enea_prices entry.
        """
        cfg = find_prices_config(self.hass, self._tariff_name)
        if cfg is None:
            return
        history = find_tariff_history(self.hass, self._tariff_name, self._dashboard_data)
        if history is not None:
            cfg = replace(cfg, tariff=history)

        today = dt_util.now().date()
        yesterday = today - timedelta(days=1)

        d1 = self.bill_prev_reading
        d2 = self.bill_last_reading

        prev: BillEstimate | None = None
        if d1 is not None and d2 is not None and d1 < d2:
            try:
                prev = await async_estimate_bill(
                    self.hass, self._meter_code, cfg, d1, d2, self._net_metering
                )
            except Exception as err:  # noqa: BLE001 - logged with its masked traceback
                _LOGGER.warning("Failed to estimate previous bill: %s", masked_traceback(err))

        current: BillEstimate | None = None
        if d2 is not None and d2 < yesterday:
            try:
                current = await async_estimate_bill(
                    self.hass, self._meter_code, cfg, d2, yesterday, self._net_metering
                )
            except Exception as err:  # noqa: BLE001 - logged with its masked traceback
                _LOGGER.warning("Failed to estimate current bill: %s", masked_traceback(err))

        self.bill_estimates[BILL_KEY_PREVIOUS] = prev
        self.bill_estimates[BILL_KEY_CURRENT] = current
        self.async_update_listeners()
