{% set rules = var('quality_rules', {
    'fte_min': '0.10',
    'fte_max': '1.00',
    'salary_min_chf': '50000.00',
    'salary_max_chf': '200000.00',
    'minimum_age_at_hire': 18,
    'allowed_currency': 'CHF'
}) %}

SELECT 'duplicate_hr_key' AS rule_id, CAST(matricule AS VARCHAR) AS source_key
FROM {{ ref('stg_demo_hr') }}
GROUP BY matricule
HAVING COUNT(*) > 1

UNION ALL

SELECT 'duplicate_finance_key', CAST(matricule AS VARCHAR)
FROM {{ ref('stg_demo_finance') }}
GROUP BY matricule
HAVING COUNT(*) > 1

UNION ALL

SELECT 'missing_payroll', CAST(hr.matricule AS VARCHAR)
FROM {{ ref('stg_demo_hr') }} AS hr
LEFT JOIN {{ ref('stg_demo_finance') }} AS finance ON hr.matricule = finance.matricule
WHERE finance.matricule IS NULL

UNION ALL

SELECT 'missing_hr_record', CAST(finance.matricule AS VARCHAR)
FROM {{ ref('stg_demo_finance') }} AS finance
LEFT JOIN {{ ref('stg_demo_hr') }} AS hr ON finance.matricule = hr.matricule
WHERE hr.matricule IS NULL

UNION ALL

SELECT 'source_reconciliation_mismatch', CAST(hr.matricule AS VARCHAR)
FROM {{ ref('stg_demo_hr') }} AS hr
INNER JOIN {{ ref('stg_demo_finance') }} AS finance ON hr.matricule = finance.matricule
WHERE hr.department IS DISTINCT FROM finance.department
   OR hr.team IS DISTINCT FROM finance.team
   OR hr.job_title IS DISTINCT FROM finance.job_title

UNION ALL

SELECT 'invalid_hr_fields', CAST(matricule AS VARCHAR)
FROM {{ ref('stg_demo_hr') }}
WHERE matricule IS NULL
   OR first_name IS NULL OR TRIM(first_name) = ''
   OR last_name IS NULL OR TRIM(last_name) = ''
   OR birth_date IS NULL OR hire_date IS NULL OR hire_date < birth_date
   OR department IS NULL OR team IS NULL OR job_title IS NULL
   OR is_manager IS NULL OR etp IS NULL
   OR etp < {{ rules['fte_min'] }} OR etp > {{ rules['fte_max'] }}
   OR hire_date < birth_date + INTERVAL '{{ rules["minimum_age_at_hire"] }} years'

UNION ALL

SELECT 'invalid_payroll_fields', CAST(matricule AS VARCHAR)
FROM {{ ref('stg_demo_finance') }}
WHERE matricule IS NULL OR annual_salary IS NULL
   OR annual_salary < {{ rules['salary_min_chf'] }}
   OR annual_salary > {{ rules['salary_max_chf'] }}
   OR currency IS DISTINCT FROM '{{ rules["allowed_currency"] }}'
