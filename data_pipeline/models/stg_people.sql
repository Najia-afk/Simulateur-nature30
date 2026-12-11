{{ config(materialized='view') }}

SELECT
    CAST(person_id AS VARCHAR) AS person_id,
    CAST(department AS VARCHAR) AS department,
    CAST(job_title AS VARCHAR) AS job_title,
    CAST(fte AS DOUBLE) AS fte,
    CAST(is_manager AS BOOLEAN) AS is_manager
FROM read_parquet(
    '{{ env_var("ELT_LANDING_PATH") | replace("\\", "/") | replace("'", "''") }}'
)
