-- Read-only. Trips whose name does not follow Place-MMYYYY (e.g. Vancouver-102026).
-- The month and year in the name decide the trip's year on Traveling Stats
-- and its place in every trip list; a name without them falls back to its
-- expense dates. Fix names with Admin > Expenses ("Or a new trip") or the
-- rename template in the PR's "Your steps".
SELECT trip,
       MIN(date) AS first_day,
       MAX(date) AS last_day,
       COUNT(*)  AS expenses
FROM expense
WHERE category = 'Traveling'
  AND trip IS NOT NULL AND btrim(trip) <> ''
  AND btrim(trip) !~ '^\S.*-(0[1-9]|1[0-2])(19|20)[0-9]{2}$'
GROUP BY trip
ORDER BY MAX(date) DESC;
