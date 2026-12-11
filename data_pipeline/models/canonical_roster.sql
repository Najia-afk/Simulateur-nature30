SELECT
    person_id,
    department,
    job_title,
    fte,
    is_manager
FROM {{ ref('stg_people') }}
