-- Runs once when the MySQL container is first created.
-- Defence in depth: LLM-written SQL runs as a user that can only SELECT.
CREATE USER IF NOT EXISTS 'copilot_ro'@'%' IDENTIFIED BY 'copilot_ro_pw';
GRANT SELECT ON erp.* TO 'copilot_ro'@'%';
FLUSH PRIVILEGES;
