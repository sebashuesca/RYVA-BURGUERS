-- Crea (idempotente) la base aislada de pruebas y otorga permisos al usuario de la app.
-- Uso (la contraseña root se lee del entorno del contenedor, nunca se escribe aquí):
--   Get-Content scripts/ensure_test_db.sql | docker exec -i ryva-mariadb sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD"'
CREATE DATABASE IF NOT EXISTS ryva_burgers_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
GRANT ALL PRIVILEGES ON ryva_burgers_test.* TO 'ryva_app'@'%';
FLUSH PRIVILEGES;
