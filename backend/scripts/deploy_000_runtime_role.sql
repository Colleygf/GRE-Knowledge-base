-- Empty Docker database only. psql reads the secret from environment, never argv.
\getenv gre_app_password GRE_APP_PASSWORD
CREATE ROLE gre_app LOGIN PASSWORD :'gre_app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
