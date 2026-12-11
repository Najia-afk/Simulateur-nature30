{% set mapping = var('finance_mapping', {
    'matricule': 'person_ref',
    'department': 'cost_department',
    'team': 'cost_team',
    'job_title': 'payroll_role',
    'annual_salary': 'annual_gross_100pct',
    'currency': 'pay_currency'
}) %}

SELECT
    CAST({{ adapter.quote(mapping['matricule']) }} AS VARCHAR) AS matricule,
    CAST({{ adapter.quote(mapping['department']) }} AS VARCHAR) AS department,
    CAST({{ adapter.quote(mapping['team']) }} AS VARCHAR) AS team,
    CAST({{ adapter.quote(mapping['job_title']) }} AS VARCHAR) AS job_title,
    TRY_CAST({{ adapter.quote(mapping['annual_salary']) }} AS DECIMAL(12, 2)) AS annual_salary,
    CAST({{ adapter.quote(mapping['currency']) }} AS VARCHAR) AS currency
FROM read_parquet('{{ env_var("DEMO_FINANCE_LANDING_PATH", "/tmp/nature30-demo-finance.parquet") | replace("'", "''") }}')
