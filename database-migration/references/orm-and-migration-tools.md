# ORM & Migration Tooling Reference

Apply this reference alongside the active engine reference when migrations are generated or executed through an **ORM or migration framework**.

---

## 1. Universal ORM & Tooling Hazards

- **Always inspect generated SQL**: ORM schema-diff generators routinely misinterpret a column rename as **`DROP COLUMN` + `ADD COLUMN`**, silently destroying data.
- **Never edit released migration history**: Modifying an already-applied migration breaks checksum validation (`Flyway`, `Prisma`, `Liquibase`) or causes schema drift across environments. Always add a new forward migration.
- **Transaction wrapper trap**: Many frameworks wrap each migration file in `BEGIN ... COMMIT` by default—which **breaks** PostgreSQL `CREATE INDEX CONCURRENTLY` and MySQL implicit-commit assumptions. Explicitly opt out of the transaction wrapper when required.

---

## 2. Framework-Specific Footguns

### Prisma
- **Banned on non-disposable DBs**: `prisma migrate reset`, `prisma db push --force-reset`, and `prisma db push --accept-data-loss`. Never run `prisma migrate dev` against shared dev, staging, or production (it uses a shadow DB and can prompt/attempt resets on drift).
- **Safe workflow**: Generate SQL via `prisma migrate dev --create-only` against a local disposable/shadow DB, inspect and edit `migration.sql` (e.g., to add `CONCURRENTLY`, `NOT VALID`, or `lock_timeout`), inspect drift via `prisma migrate diff`, and apply via `prisma migrate deploy`.
- **PostgreSQL `CONCURRENTLY` note**: Prisma executes each `migration.sql` inside a transaction on PostgreSQL, which rejects `CREATE INDEX CONCURRENTLY`—split concurrent index builds into a separate non-transactional execution step or check target runner behavior.

### Laravel (Eloquent / Artisan)
- **Banned on non-disposable DBs**: `php artisan migrate:fresh`, `migrate:refresh`, `migrate:reset`, and `db:wipe`.
- **Preview & lock safety**: Inspect generated SQL with `php artisan migrate --pretend`. Be cautious with `->change()` (requires `doctrine/dbal` on older Laravel and can emit `COPY`/rewrite DDL).
- **No live Eloquent models in migrations**: Model scopes, casts, `$fillable`, observers, and events change over time and break historical migrations. Use `DB::table(...)` for small atomic adjustments and separate chunked Artisan commands/jobs for large backfills.

### Django
- **Historical models in `RunPython`**: Never import live models (`from app.models import User`) inside `RunPython`—always use `apps.get_model("app", "User")` so migrations remain valid after future model refactors.
- **Expand / Contract**: Use `migrations.SeparateDatabaseAndState` to drop fields from Django state before dropping the physical DB column in a later deploy.
- **Concurrent indexes**: Set `atomic = False` on the `Migration` class and use `AddIndexConcurrently` / `RemoveIndexConcurrently` (`django.contrib.postgres.operations`). Always inspect SQL with `python manage.py sqlmigrate <app> <num>`.

### Rails (ActiveRecord)
- **Non-blocking Postgres indexes**: Use `disable_ddl_transaction!` with `add_index ..., algorithm: :concurrently` and `remove_index ..., algorithm: :concurrently`.
- **Reversibility**: Use explicit `up` and `down` methods when `change` cannot safely reverse data transforms or `remove_column` without full type/options.
- **Rolling deploys**: Add `self.ignored_columns += ["old_col"]` to the model and deploy **before** dropping `old_col` in a subsequent migration. Pair with the `strong_migrations` gem.

### Alembic (SQLAlchemy)
- **Autogenerate blind spots**: `alembic revision --autogenerate` can miss partial/functional indexes, `CHECK` constraints, `server_default` nuances, custom Postgres `ENUM` value changes, and turns renames into drop+add. Always review and edit the generated script.
- **Transaction control & SQLite**: Use `with op.get_context().autocommit_block():` for PG `CONCURRENTLY`; use `with op.batch_alter_table(...)` for SQLite 12-step rebuilds.

### TypeORM / Sequelize / Drizzle / Knex
- **Auto-sync ban**: Keep `synchronize: false` (TypeORM) and never use `sequelize.sync({ force: true })` or `sync({ alter: true })` outside isolated disposable tests.
- **Drizzle**: Prefer `drizzle-kit generate` + reviewed SQL migrations over `drizzle-kit push` for shared/production databases.
- **Knex**: Export `exports.config = { transaction: false };` when running `CREATE INDEX CONCURRENTLY`.

### EF Core (.NET)
- **Banned on non-disposable DBs**: `Database.EnsureDeleted()` and `dotnet ef database drop`.
- **No app-boot migrations**: Never auto-run `Database.Migrate()` on application startup across horizontally scaled replicas (causes concurrent lock races and mid-DDL kills by healthcheck probes).
- **Safe workflow**: Generate reviewable, idempotent SQL via `dotnet ef migrations script --idempotent` for production deployments, and inspect EF-generated column renames/type changes for hidden `DROP + ADD` or table rebuilds.

### GORM / Ent (Go)
- **No `AutoMigrate` in production**: Never run `db.AutoMigrate(...)` or `ent.Schema.Create(...)` against non-disposable databases—auto-migration lacks `lock_timeout` guards, causes startup races across replicas, and can emit unsafe diffs.
- **Safe workflow**: Use versioned SQL migrations (`atlas`, `goose`, `golang-migrate`) and inspect every generated diff before execution.

### Flyway / Liquibase / Goose / golang-migrate / Atlas
- **Checksums & undo**: Treat applied migrations as immutable; prefer forward-fix migrations over Flyway Undo in production.
- **Transaction opt-out**: Use `-- +goose NO TRANSACTION` in Goose when running non-transactional DDL; use `atlas migrate lint` to catch destructive/locking DDL in CI.
