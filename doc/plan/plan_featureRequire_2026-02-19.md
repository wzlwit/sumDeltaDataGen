# Implementation Plan: Sum Data Generator

## Context

This project builds a **synthetic data generator** for time-series summary (sum) tables. The tool reads metadata from Delta tables (local or Azure Data Lake Storage), discovers dimension and summary table schemas, then generates randomized but schema-compliant data at 15-minute intervals. The intended outcome is a desktop application (PyQt6 given the project init) that lets analysts create realistic test datasets for development, testing, or demos—without exposing production data.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        PyQt6 UI                             │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐        │
│  │ Metadata │ │  Table   │ │  Config  │ │  Output  │        │
│  │  Source  │ │ Selection│ │  Panel   │ │ & Logs   │        │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘        │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                     Core Services                           │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐       │
│  │ MetadataLoader│  │ DataGenerator│  │ DeltaWriter │       │
│  └──────────────┘  └──────────────┘  └──────────────┘       │
│         │                  │                  │              │
│         ▼                  ▼                  ▼              │
│  ┌──────────────────────────────────────────────────┐       │
│  │           Storage Abstraction Layer              │       │
│  │   (Local FS  ←→  ADLS via azure-storage-file-datalake)   │
│  └──────────────────────────────────────────────────┘       │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
              Delta Lake (via delta-rs / deltalake)
```

**Key design decisions:**

1. **Storage abstraction**: Single interface for local and ADLS paths; auth handled via config.
2. **Metadata snapshots**: JSON files store schemas, column roles, and max values—but NOT dim values (loaded fresh each run).
3. **Delta Lake**: Use `deltalake` (delta-rs Python bindings) for reading/writing Delta format with partition support.
4. **Background workers**: QThread workers for metadata loading and data generation to keep UI responsive.
5. **Configuration persistence**: JSON settings file stores user preferences between sessions.

---

## Implementation Steps

### Phase 1: Project Foundation

| # | Task | Files | Dependencies |
|---|------|-------|--------------|
| 1.1 | Set up dependencies | `requirements.txt`, `pyproject.toml` | — |
| 1.2 | Create storage abstraction | `src/storage/base.py`, `src/storage/local.py`, `src/storage/adls.py` | 1.1 |
| 1.3 | Create config/settings manager | `src/config/settings.py` | 1.1 |
| 1.4 | Create main window skeleton | `src/ui/main_window.py` | 1.1 |

**1.1 Dependencies** (add to `requirements.txt`):
```
PyQt6>=6.6
deltalake>=0.15
azure-storage-file-datalake>=12.14
azure-identity>=1.15
polars>=0.20
```

**1.2 Storage abstraction**:
- `StorageBase` (ABC): `list_tables()`, `read_delta()`, `write_delta()`, `exists()`, `auth_config`
- `LocalStorage`: Implements using `pathlib` + `deltalake`
- `ADLSStorage`: Uses `azure-storage-file-datalake` + `deltalake` with fsspec

**1.3 Settings manager**:
- Load/save JSON from `config/app_settings.json`
- Dataclass for typed access: source type, auth, selected table, partition cols, etc.

---

### Phase 2: Metadata Loading

| # | Task | Files | Dependencies |
|---|------|-------|--------------|
| 2.1 | Metadata loader service | `src/services/metadata_loader.py` | 1.2 |
| 2.2 | Schema/role detection | `src/services/schema_analyzer.py` | 2.1 |
| 2.3 | Dim value loader | `src/services/dim_loader.py` | 2.1 |
| 2.4 | Max value calculator | `src/services/max_value_calculator.py` | 2.1 |
| 2.5 | Snapshot persistence | `src/services/snapshot_manager.py` | 2.2, 2.4 |

**2.1 MetadataLoader**:
- Auto-detect local vs ADLS from path prefix
- Discover tables matching `dim_*` and `sum_*` patterns
- Return list of table names with paths

**2.2 SchemaAnalyzer**:
- Read Delta schema via `deltalake.DeltaTable.schema()`
- Classify columns: `dim/key` (string), `date/time` (date/timestamp), `measure` (numeric)
- Return `TableSchema` dataclass with column roles

**2.3 DimLoader**:
- For each dim table, load distinct values for key/dim columns into memory (polars DataFrame)
- No persistence—always fresh from source

**2.4 MaxValueCalculator**:
- For measure columns in sum tables, compute `max()` via polars
- Return dict `{column_name: max_value}`

**2.5 SnapshotManager**:
- Save: `config/schemas/<table>.json`, `config/max_<sum_table>.json`
- Load: Restore schemas and max values without re-scanning

---

### Phase 3: UI Components

| # | Task | Files | Dependencies |
|---|------|-------|--------------|
| 3.1 | Metadata source panel | `src/ui/panels/source_panel.py` | 1.4, 2.1 |
| 3.2 | Table selection panel | `src/ui/panels/table_panel.py` | 3.1 |
| 3.3 | Configuration panel | `src/ui/panels/config_panel.py` | 3.2 |
| 3.4 | Output & logs panel | `src/ui/panels/output_panel.py` | 3.3 |
| 3.5 | Progress/status bar | `src/ui/widgets/progress_widget.py` | 1.4 |

**3.1 Source Panel**:
- Radio: Local / ADLS
- Path input + browse button (local) or ADLS URL input
- Auth section: Login / Account Key / SAS token
- "Load Metadata" and "Re-scan" buttons

**3.2 Table Panel**:
- Dropdown: Select sum table
- Schema preview table (columns, types, roles)
- Dim tables list (read-only)

**3.3 Config Panel**:
- Date range: Start (default 2024-01-01), End (default today)
- Days-to-refresh spinbox
- Day selection mode: Radio (Random days / Last X days)
- Rows-per-interval dropdown (1–10+, default 5)
- Measure multiplier dropdown (0.5–3.0, step 0.5, default 1.0)
- Partition columns multi-select list

**3.4 Output Panel**:
- Output path (local or ADLS)
- Auth section (if ADLS)
- Output table name preview
- Generate button
- Logs text area
- Summary stats after completion

---

### Phase 4: Data Generation Engine

| # | Task | Files | Dependencies |
|---|------|-------|--------------|
| 4.1 | Time interval generator | `src/services/interval_generator.py` | — |
| 4.2 | Dim combination sampler | `src/services/dim_sampler.py` | 2.3 |
| 4.3 | Measure value generator | `src/services/measure_generator.py` | 2.4 |
| 4.4 | Row assembler | `src/services/row_assembler.py` | 4.1, 4.2, 4.3 |
| 4.5 | Data generator orchestrator | `src/services/data_generator.py` | 4.4 |

**4.1 IntervalGenerator**:
- Given a date, generate all 96 intervals (00:00, 00:15, ..., 23:45)
- Return list of `datetime` objects

**4.2 DimSampler**:
- Given dim values dict and target row count, sample random combinations
- High variance: Sometimes repeat, sometimes unique

**4.3 MeasureGenerator**:
- Given max values dict and multiplier, generate random values
- `random.uniform(0, max_val * multiplier)` for each measure

**4.4 RowAssembler**:
- Combine interval, dim sample, measures
- Add derived fields: `DateId` (YYYYMMDD int), `sum_date` (datetime), `processTime` (now)

**4.5 DataGenerator**:
- Orchestrate: for each refresh date → generate intervals → assemble rows
- Emit progress signals for UI
- Return polars DataFrame with all generated data

---

### Phase 5: Output Writing

| # | Task | Files | Dependencies |
|---|------|-------|--------------|
| 5.1 | Schema builder | `src/services/schema_builder.py` | 2.2 |
| 5.2 | Delta writer service | `src/services/delta_writer.py` | 5.1, 1.2 |
| 5.3 | Partition handler | `src/services/partition_handler.py` | 5.2 |

**5.1 SchemaBuilder**:
- Base = original sum table schema
- Ensure `DateId`, `sum_date`, `processTime` columns present
- Return pyarrow schema

**5.2 DeltaWriter**:
- Write polars DataFrame to Delta using `deltalake.write_deltalake()`
- Support both local and ADLS paths

**5.3 PartitionHandler**:
- Configure partition columns from user selection
- Use `mode="overwrite"` with `partition_filters` to only overwrite regenerated dates

---

### Phase 6: Background Workers & Integration

| # | Task | Files | Dependencies |
|---|------|-------|--------------|
| 6.1 | Metadata worker | `src/workers/metadata_worker.py` | 2.1–2.5 |
| 6.2 | Generation worker | `src/workers/generation_worker.py` | 4.5, 5.2 |
| 6.3 | Main window integration | `src/ui/main_window.py` | 3.*, 6.* |
| 6.4 | App entry point | `src/main.py` | 6.3 |

**6.1 MetadataWorker (QThread)**:
- Signals: `progress(int, str)`, `finished(MetadataResult)`, `error(str)`
- Run metadata loading in background

**6.2 GenerationWorker (QThread)**:
- Signals: `progress(int, str)`, `finished(GenerationResult)`, `error(str)`
- Run data generation and writing in background

---

## Testing Strategy

| Component | Test Type | Key Assertions |
|-----------|-----------|----------------|
| Storage abstraction | Unit | Local read/write, mock ADLS |
| SchemaAnalyzer | Unit | Correct role detection for known schemas |
| IntervalGenerator | Unit | 96 intervals per day, correct times |
| DimSampler | Unit | Output size matches request, values from source |
| MeasureGenerator | Unit | Values in range `[0, max*multiplier]` |
| RowAssembler | Unit | All required columns present, correct types |
| DataGenerator | Integration | End-to-end generation for mock inputs |
| DeltaWriter | Integration | Partition structure correct, data readable |
| UI panels | Manual | Interaction flow, validation messages |

**Test files:**
- `tests/test_storage.py`
- `tests/test_schema_analyzer.py`
- `tests/test_generators.py`
- `tests/test_data_generator.py`
- `tests/test_delta_writer.py`

---

## Risks and Open Questions

1. **ADLS authentication complexity**: Multiple auth methods (login, account key, SAS) need careful handling. Consider using `DefaultAzureCredential` for login flow.

2. **Delta-rs + ADLS compatibility**: Verify `deltalake` supports ADLS writes with partition overwrites. May need fsspec configuration.

3. **Memory for large dim tables**: Loading all distinct dim values into memory could be problematic. Mitigation: Lazy loading or sampling for extremely large dims.

4. **Partition overwrite semantics**: Need to confirm `deltalake` supports overwriting specific partitions without touching others.

5. **Date/time handling**: Clarify timezone assumptions for `sum_date` and `processTime`.

6. **Row count variance**: "Built-in high randomness" for rows-per-interval needs specification (e.g., ±50%? Poisson distribution?).
