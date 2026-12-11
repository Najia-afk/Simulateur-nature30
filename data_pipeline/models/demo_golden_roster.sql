{% set policy = var('mdm_policy', {
    'match_key': 'matricule',
    'employee_master_model': 'stg_demo_hr',
    'compensation_model': 'stg_demo_finance'
}) %}

SELECT
    hr.matricule,
    hr.first_name,
    hr.last_name,
    hr.department,
    hr.team,
    hr.birth_date,
    hr.hire_date,
    hr.job_title,
    hr.is_manager,
    hr.etp,
    finance.annual_salary
FROM {{ ref(policy['employee_master_model']) }} AS hr
INNER JOIN {{ ref(policy['compensation_model']) }} AS finance
    ON hr.{{ adapter.quote(policy['match_key']) }} = finance.{{ adapter.quote(policy['match_key']) }}
