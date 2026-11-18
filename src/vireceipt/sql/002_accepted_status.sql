DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'vireceipt_requests'::regclass
            AND conname = 'vireceipt_requests_status_correction_check'
    ) THEN
        ALTER TABLE vireceipt_requests
            DROP CONSTRAINT vireceipt_requests_status_check,
            DROP CONSTRAINT vireceipt_requests_check,
            ADD CONSTRAINT vireceipt_requests_status_correction_check CHECK (
                (status IN ('review', 'accepted') AND correction IS NULL)
                OR (status = 'corrected' AND correction IS NOT NULL)
            );
    END IF;
END;
$$;
