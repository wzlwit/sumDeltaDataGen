# Sum Data Generator

## Implementation Status

| Phase | Feature | Status |
|-------|---------|--------|
| 1 | Core UI framework (PyQt6) | Done |
| 2 | Storage backends (Local, ADLS, Fabric SQL) | Done |
| 2 | Table discovery and schema analysis | Done |
| 3 | Metadata save/load functionality | Done |
| 3 | Dimension table generation | Done |
| 3 | MAX value loading | Done |
| 4-6 | Data generation engine | Pending |
| 4-6 | Output writing | Pending |

---

## Feature Requirements

### Metadata Source
- [x] Auto-detect Local folder or ADLS
- [x] ADLS authentication: Default Credential, Account Key, SAS
- [x] Fabric SQL Endpoint support with browser login
- [x] Token caching for Fabric SQL (auto-reconnect)
- [x] Gen Meta button - discover tables from source
- [x] Meta From File button - load saved metadata

### Metadata Loading and Snapshots
- [x] Discover dim and sum tables by naming convention
- [x] Load schemas and classify column roles (key, dim, date, time, measure)
- [x] Save metadata snapshots to JSON
- [x] Auto-save metadata every 60 seconds
- [x] Version tracking with schema hash

### Dimension Tables
- [x] Use original dim delta tables as source of unique values
- [x] Load all distinct values for key/dim columns
- [x] Generate new dim tables from source queries
- [x] Generate dim tables from manual list entry
- [x] Link sum columns to existing dim tables (FK mapping)

### Sum Tables
- [x] Detect measure columns (numeric types)
- [x] Detect time granularity columns (sum_hour, aggr_min, etc.)
- [x] Compute max values per measure (Load Max Values)
- [x] Cache max values in metadata
- [x] Progress tracking for MAX value loading
- [x] Sample data preview (first 5 rows)

### Sum Table Selection
- [x] User selects one sum table for generation
- [x] Schema preview shows column roles and types
- [x] Include/exclude columns with checkboxes
- [x] Color-coded role display
- [x] FK indicator for linked dimensions

### Time Range and Refresh Logic
- [x] Start date: 2024-01-01 (configurable)
- [x] End date: today (configurable)
- [x] Interval: 15 minutes (sum_date)
- [x] Days-to-refresh input (1-365)
- [x] Day selection mode:
  - [x] Random days (gap days + random from last 6 months)
  - [x] Last X days (most recent calendar days)

### Required and Derived Fields
- [ ] DateId (auto-added if missing)
- [ ] sum_date (auto-added if missing)
- [ ] processTime (always added for refreshed dates)

### Partition Strategy
- [x] Multi-select list of eligible partition columns
- [x] Default selection: DateId
- [x] User may add/remove partition columns
- [x] Partition order preview

### Output Destination
- [x] Local Delta folder or ADLS Delta path
- [x] Output destination independent from input
- [x] ADLS auth supported for output
- [x] Output table naming: `sum_<stem>_15m_<avgRowNum>`

### Output Schema
- [ ] Base schema from original sum table
- [ ] Add DateId, sum_date, processTime columns
- [ ] Schema preview

### Rows-per-Interval
- [x] Editable dropdown selector
- [x] Default = 10
- [x] Presets: 10, 20, 30, 40, 50

### Measure Multiplier
- [x] Spinner control (0.1 - 10.0)
- [x] Default = 1.0
- [x] One decimal place precision
- [ ] Applied as: `measure_value = random(0, max_value * multiplier)`

### Data Generation Logic (Phase 4-6)
- [ ] For each regeneration DateId:
  - [ ] Generate all 15-minute intervals
- [ ] Rows per interval with high randomness
- [ ] Dim combinations from loaded distinct values
- [ ] Measures: uniform random from 0 to (max_value * multiplier)
- [ ] Assign sum_date, DateId, processTime

### Output Writing (Phase 4-6)
- [ ] Write to local or ADLS Delta
- [ ] Apply selected partition columns
- [ ] Overwrite partitions for regenerated days only

### Validation
- [x] Metadata loaded check
- [x] Sum table selected check
- [x] Output destination valid check
- [x] Days-to-refresh > 0 check

### Execution and Logging
- [x] Background processing with QThread workers
- [x] Progress bar in status bar
- [x] Logs panel with timestamps
- [x] Color-coded log levels (info, warning, error, success)
- [x] Clear logs button
- [ ] Summary after completion

### Settings and Persistence
- [x] Save all settings to `config/app_settings.json`
- [x] Restore settings on startup
- [x] Auto-save metadata every 60 seconds
- [x] Token caching for Fabric SQL (~/.sumdatagen/fabric_token_cache.json)
