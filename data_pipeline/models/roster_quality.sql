{% set rules = var('rules') %}

{% for rule in rules %}
{% if rule['id'] == 'not_null' %}
{% for column in rule['parameters']['columns'] %}
SELECT 'not_null:{{ column }}' AS violation
FROM {{ ref('canonical_roster') }}
WHERE {{ column }} IS NULL
{% if not loop.last %}UNION ALL{% endif %}
{% endfor %}
{% elif rule['id'] == 'unique' %}
SELECT 'unique:{{ rule['parameters']['column'] }}' AS violation
FROM {{ ref('canonical_roster') }}
GROUP BY {{ rule['parameters']['column'] }}
HAVING COUNT(*) > 1
{% elif rule['id'] == 'range' %}
SELECT 'range:{{ rule['parameters']['column'] }}' AS violation
FROM {{ ref('canonical_roster') }}
WHERE {{ rule['parameters']['column'] }} < {{ rule['parameters']['min'] }}
   OR {{ rule['parameters']['column'] }} > {{ rule['parameters']['max'] }}
{% endif %}
{% if not loop.last %}UNION ALL{% endif %}
{% endfor %}
