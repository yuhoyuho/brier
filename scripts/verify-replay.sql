-- The runner always creates a fresh database, so these rows belong to this verification.
DO $$
BEGIN
    IF (SELECT count(*) FROM runs) <> 1
       OR NOT EXISTS (SELECT 1 FROM runs WHERE dataset = 'synthetic' AND kind = 'walkforward')
       OR NOT EXISTS (SELECT 1 FROM predictions)
       OR NOT EXISTS (SELECT 1 FROM v_eval_rows WHERE eligible) THEN
        RAISE EXCEPTION 'Replay requires a synthetic run with predictions and eligible rows';
    END IF;
    IF EXISTS (
        SELECT 1 FROM predictions
        GROUP BY run_id, model_key, ticker_code, prediction_date
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION 'Duplicate prediction key';
    END IF;
END
$$;

SELECT 'run', id, run_version, config_hash, data_hash
FROM runs
ORDER BY id;

SELECT 'prediction', run_id, model_key, ticker_code, prediction_date, p_up
FROM predictions
ORDER BY run_id, model_key, ticker_code, prediction_date;

SELECT 'eligible', run_id, ticker_code, prediction_date, y
FROM v_eval_rows
WHERE eligible
ORDER BY run_id, ticker_code, prediction_date;

SELECT 'brier', p.run_id, p.model_key, count(*),
       avg(power(p.p_up::numeric - e.y, 2))
FROM predictions p
JOIN v_eval_rows e USING (run_id, ticker_code, prediction_date)
WHERE e.eligible
GROUP BY p.run_id, p.model_key
ORDER BY p.run_id, p.model_key;
