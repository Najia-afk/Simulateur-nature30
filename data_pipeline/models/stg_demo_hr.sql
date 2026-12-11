{% set mapping = var('hr_mapping', {
    'matricule': 'employee_key',
    'first_name': 'given_name',
    'last_name': 'family_name',
    'birth_date': 'date_of_birth',
    'hire_date': 'employment_start',
    'department': 'department_name',
    'team': 'team_name',
    'job_title': 'position_title',
    'is_manager': 'manager_flag',
    'etp': 'activity_rate'
}) %}

SELECT
    CAST({{ adapter.quote(mapping['matricule']) }} AS VARCHAR) AS matricule,
    CAST({{ adapter.quote(mapping['first_name']) }} AS VARCHAR) AS first_name,
    CAST({{ adapter.quote(mapping['last_name']) }} AS VARCHAR) AS last_name,
    TRY_CAST({{ adapter.quote(mapping['birth_date']) }} AS DATE) AS birth_date,
    TRY_CAST({{ adapter.quote(mapping['hire_date']) }} AS DATE) AS hire_date,
    CAST({{ adapter.quote(mapping['department']) }} AS VARCHAR) AS department,
    CAST({{ adapter.quote(mapping['team']) }} AS VARCHAR) AS team,
    CAST({{ adapter.quote(mapping['job_title']) }} AS VARCHAR) AS job_title,
    TRY_CAST({{ adapter.quote(mapping['is_manager']) }} AS BOOLEAN) AS is_manager,
    TRY_CAST({{ adapter.quote(mapping['etp']) }} AS DECIMAL(4, 2)) AS etp
FROM read_parquet('{{ env_var("DEMO_HR_LANDING_PATH", "/tmp/nature30-demo-hr.parquet") | replace("'", "''") }}')
