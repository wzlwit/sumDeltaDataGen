# Changelog

## [0.1.0] - 2026-02-20

### Added
- **Elapsed Time Tracking**: Operation logs now show elapsed time
  - `start_operation(name)` - Start timing an operation
  - `end_operation(success)` - End timing and log total duration
  - `log(message, level, show_elapsed=True)` - Show elapsed time in progress logs
  - Formatted as HH:MM:SS, MM:SS, or Xs depending on duration

### Features
- Multiple data source support (Local, ADLS, Fabric SQL Endpoint)
- Automatic table discovery and schema analysis
- Dimension table generation from source queries or manual entry
- MAX value calculation with progress tracking
- Sample data preview
- Metadata save/load with auto-save
- Token caching for Fabric SQL authentication
- Color-coded logs (info, warning, error, success)

### Implemented Operations with Elapsed Time
- Load MAX values for measure columns
- Load sample data preview
- Generate dimension tables from queries
- Generate dimension tables from manual lists

### Optimizations
- Fixed build backend in pyproject.toml
- Removed debug print statements
- Added proper type hints throughout
- Fixed column role assignment bug in `add_dim_table()`
- Optimized ADLS path iteration
- Cleaned up exception handling

### Documentation
- Created comprehensive README.md
- Updated feature requirements with implementation status
- Added this changelog

## [Phase 4-6] - Planned

### To Be Implemented
- Data generation engine
- Delta table writing
- Partition overwrite logic
- Final summary reporting
