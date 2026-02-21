# Sum Delta Data Generator

A PyQt6 desktop application for generating synthetic summary data from Delta Lake tables. Designed for testing and development scenarios where realistic aggregated data is needed.

## Features

- **Multiple Data Sources**: Connect to Local folders, Azure Data Lake Storage (ADLS), or Microsoft Fabric SQL Endpoints
- **Automatic Schema Detection**: Discovers dimension and summary tables, classifies column roles (key, dimension, date, time, measure)
- **Metadata Management**: Save and load metadata snapshots for quick project restoration
- **Dimension Table Generation**: Create dimension tables from distinct column values
- **Configurable Data Generation**: Control rows per interval, measure multipliers, date ranges, and partition strategies
- **Real-time Progress**: Background processing with progress indicators and detailed logging

## Requirements

- Python 3.13+
- ODBC Driver 17 for SQL Server (for Fabric SQL connections)

## Installation

```bash
# Clone the repository
git clone <repository-url>
cd sumDeltaDataGen

# Install dependencies
pip install -r requirements.txt

# Or using pyproject.toml
pip install -e .
```

### System Dependencies

For Microsoft Fabric SQL Endpoint connections, install the ODBC Driver:
- [Download ODBC Driver 17 for SQL Server](https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server)

## Usage

```bash
# Run the application
python -m src.main
```

### Workflow

1. **Source Tab**: Configure your data source
   - Local: Browse to a folder containing Delta tables
   - ADLS: Enter the `abfss://` URL with authentication
   - Fabric SQL: Enter server address and authenticate via browser

2. **Table Selection Tab**: Review discovered tables
   - Dimension tables (prefixed with `dim_`)
   - Summary tables (prefixed with `sum_`, `aggr_`, or `fact_`)
   - View and modify column roles
   - Generate or link dimension tables for foreign keys

3. **Configuration Tab**: Set generation parameters
   - Date range for data generation
   - Days to refresh (random or last X days)
   - Rows per 15-minute interval
   - Measure value multiplier
   - Partition columns

4. **Output Tab**: Configure output and generate
   - Select local or ADLS output destination
   - View generation logs
   - Monitor progress

## Project Structure

```
sumDeltaDataGen/
├── src/
│   ├── main.py                 # Application entry point
│   ├── config/
│   │   └── settings.py         # Settings management
│   ├── services/
│   │   ├── metadata_loader.py  # Table discovery
│   │   ├── schema_analyzer.py  # Column role classification
│   │   ├── dim_loader.py       # Dimension value loading
│   │   ├── max_value_calculator.py  # Measure statistics
│   │   └── snapshot_manager.py # Metadata persistence
│   ├── storage/
│   │   ├── base.py             # Abstract storage interface
│   │   ├── local.py            # Local filesystem backend
│   │   ├── adls.py             # Azure Data Lake backend
│   │   └── fabric_sql.py       # Fabric SQL Endpoint backend
│   └── ui/
│       ├── main_window.py      # Main application window
│       ├── panels/
│       │   ├── source_panel.py # Source configuration
│       │   ├── table_panel.py  # Table selection & schema
│       │   ├── config_panel.py # Generation settings
│       │   └── output_panel.py # Output & logging
│       └── widgets/
│           └── progress_widget.py  # Progress indicators
├── config/
│   └── app_settings.json       # Persisted settings
├── tests/                      # Test files
├── doc/                        # Documentation
├── pyproject.toml              # Project configuration
└── requirements.txt            # Dependencies
```

## Configuration

Settings are persisted in `config/app_settings.json` and include:
- Source/output paths and authentication
- Selected tables and column configurations
- Generation parameters (dates, rows, multipliers)
- Partition strategy

## Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| PyQt6 | >=6.6 | Desktop UI framework |
| deltalake | >=0.15 | Delta Lake read/write |
| polars | >=0.20 | DataFrame operations |
| azure-storage-file-datalake | >=12.14 | ADLS connectivity |
| azure-identity | >=1.15 | Azure authentication |
| pyodbc | >=5.0 | Fabric SQL connectivity |

## Column Role Classification

The schema analyzer automatically classifies columns:

| Role | Detection Criteria |
|------|-------------------|
| **key** | Names containing `id`, `key`, `code`, `pk`, `fk` |
| **dim** | String columns not matching key patterns |
| **date** | Date types or names with `date`, `day`, `month`, `year` |
| **time** | Timestamp types or names with `time`, `timestamp`, `datetime` |
| **measure** | Numeric types in sum tables, or names with `count`, `total`, `sum`, `avg` |

## License

[Add license information]
