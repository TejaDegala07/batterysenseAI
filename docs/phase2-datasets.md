# BatterySense AI — Phase 2 dataset and feature notes

## Local data inventory (review date: 2026-12-25)

The configured per-user SQLite database was inspected read-only before Phase 2 changes. It contained one battery reading, one system reading, one process snapshot, one startup inventory refresh, and one device record. Battery/system timestamps covered one instant only. The battery capacity and cycle fields were cross-checked against a Windows battery report; host-specific values are intentionally omitted from tracked documentation. It is not a longitudinal dataset. The existing system sample had a non-null GPU value despite the current collector intentionally returning unavailable; its provenance is unknown and the pipeline does not treat it as verified.

New samples carry a shared `sample_id`, system rows identify when slow-changing static readings were actually collected, and process snapshots store process creation time to distinguish PID reuse. Schema version 4 migrations are additive and include nullable GPU source and process creation fields. Legacy rows remain preserved, but rows without sample IDs are not paired across tables. Historical GPU numbers without an explicit provider source remain in an audit-only column and are excluded from model features. Legacy process rows without start time are explicitly marked as lacking process-instance provenance.

## Public sources reviewed

| Dataset | Measurements / objective | Availability and licensing | BatterySense relevance |
|---|---|---|---|
| [Oxford Battery Degradation Dataset 1](https://doi.org/10.5287/bodleian:KO2kdmYGg) | Long-term aging experiments for 8 Kokam 740 mAh pouch cells. | Public Oxford Research Archive record; source material identifies ODC-ODbL. Attribution/share-alike requirements apply; review the archive's current terms before redistribution. | Cell degradation only; not laptop OS/workload/runtime. |
| [Oxford energy trading battery degradation dataset](https://ora.ox.ac.uk/objects/uuid:9aae61af-2949-49f1-8ad5-6aea448979e5) | Six cells in a year-long grid-storage cycling experiment; profiles include current, voltage, temperature, and monthly capacity measurements. | Public CSVs and README; ORA record specifies ODC-ODbL. Cite Reniers, Mulder & Howey (2020), University of Oxford, DOI 10.5287/bodleian:gJPdDzvP4. | Potential external degradation benchmarking only; not laptop usage or runtime. |
| [Severson et al. fast-charge dataset](https://data.matr.io/1/projects/5c48dd2bc625d700019f3204) | 124 commercial LFP/graphite cells cycled to failure under fast-charge policies, with cell-level charge/cycle measurements. | MATR record offers structured and CSV downloads and states CC BY 4.0. Cite Severson et al., *Nature Energy* 4, 383–391 (2019), DOI 10.1038/s41560-019-0356-8. | Cycle-life/degradation research, not laptop runtime. |
| [CALCE Battery Data](https://calce.umd.edu/battery-data) | Cell experiments including cycling, storage, dynamic profiles, OCV and impedance across cell types/chemistries. | CALCE page describes open access and lists files/citations, but the page reviewed did not state a data reuse license. Confirm per-file terms before redistribution. | SOC/health/degradation research, not laptop OS telemetry. |
| [NASA Li-ion Battery Aging Datasets catalog](https://data.nasa.gov/dataset/li-ion-battery-aging-datasets) | Catalog description covers laboratory charge/discharge/EIS cycling and run-to-failure cells with voltage/current/temperature. | Current catalog lists no data resource and no specified license. Original historic source is DASHLINK resource 133; availability/terms must be reverified before use. | Possible degradation reference only if source files and terms are available; not laptop runtime. |

No publicly available dataset reviewed here supplies verified, synchronized Windows laptop SOC + workload + brightness + battery-endpoint runtime labels. Cell-level laboratory datasets must not be relabeled as laptop runtime data. No external data was downloaded or merged into the local database.

## Unit and cleaning conventions

- Time columns parse to UTC-aware timestamps; invalid timestamps are counted and remain as missing timestamps rather than being fabricated.
- Existing collector units are retained: battery/system percentages; capacity mWh; rate mW; voltage mV; seconds; memory bytes; thermal-zone Celsius; brightness percent.
- Validity checks mark values outside declared sensor ranges as missing in the cleaned feature column but retain the row and the offending original value in a `*_raw_invalid` audit column. Genuine unusual-but-in-range readings remain unchanged.
- Exact duplicates are removed by known sample/time keys. For rows with no sample ID, only identical full payloads are deduplicated. New battery/system/process data joins only by non-null shared `sample_id` and a <=10-second timestamp tolerance. Legacy/unprovenanced rows remain separate.
- Missing optional hardware fields are not imputed. Current GPU sampling is disabled; old GPU values without source provenance are retained only for audit and are excluded from model features.
- Charge/discharge sessions require known plugged state and contiguous intervals <=120 seconds. Discharge percentage rate is positive SOC percentage points per hour between consecutive non-increasing SOC observations; it is not electrical power.
- Runtime labels are future-derived seconds to the first observed <=5% SOC point within a continuous discharge session of at least 60 seconds. They are never inferred from `psutil`'s OS time estimate. Incomplete sessions have no target.

## Feature dictionary and targets

| Feature / target | Definition | Phase 3 use and caveat |
|---|---|---|
| `health_percent_calculated` | 100 × full-charge capacity / design capacity, if both valid. | Observed capacity-ratio estimate, not an independently measured health label. |
| `capacity_degradation_percent` | 100 − calculated health percentage. | Descriptive capacity-loss proxy; a forecast target requires repeated valid measurements over time. |
| `discharge_rate_percent_per_hour` | Positive SOC points/hour lost between consecutive samples in a known continuous discharge session. | Battery state slope; not watts or app-specific consumption. |
| `cpu_percent_rolling_mean`, `memory_percent_rolling_mean` | Trailing window means grouped by PID plus process creation time; legacy rows without start time fall back to PID/name and are flagged. | Activity indicators; memory share is not energy. Legacy PID/name reuse remains uncertain. |
| `process_cpu_percent_sum`, `process_memory_percent_mean`, `process_count` | Aggregate process activity for a paired sample. | CPU sum may exceed 100% across cores; none is a power measurement. |
| `background_process_count` | Processes without a visible top-level window when Windows classification exists. | “Background” means no visible top-level window, not necessarily idle or power-hungry. |
| `session_duration_seconds` | Observed elapsed time in a contiguous known charging/discharging segment with >=2 observations. | Incomplete session duration is not a full runtime label. |
| `remaining_discharge_seconds_observed` (target) | Time from a discharge observation to the first observed <=5% SOC endpoint in the same contiguous session. | Runtime label only; exclude this and any future-derived endpoint/session-total information from predictors. |

## Candidate datasets and splitting

The CLI exports four separate candidate files: `runtime_prediction_candidates.csv` (only valid runtime labels), `degradation_candidates.csv` (only when multiple distinct health/capacity observations are available), `drain_anomaly_candidates.csv` (one row per genuine battery observation, with system context only when a shared non-null sample ID exists), and `recommendation_analysis_candidates.csv` (available paired resource context only). It also exports cleaned per-table CSVs and `dataset_quality_report.json`. Output defaults to the user's local BatterySense directory and is not committed to Git.

Recommended validation is chronological by complete session; if more than one device is later represented, group by device before temporal splitting. Never randomly split adjacent rows from the same session. Recommendation analysis candidates are descriptive data only; no recommendation engine is implemented.

## Current readiness

At the last inspected local database state: **runtime prediction: not ready** (no full observed discharge session); **degradation forecasting: not ready** (only one capacity/health observation); **personalized recommendation analysis: exploratory only** (one paired sample cannot evaluate effects); **anomaly detection: only raw-feature inspection is possible** (one battery/system point is insufficient for a baseline). The single process snapshot can support a cross-sectional resource distribution but not application energy attribution or temporal usage patterns.
