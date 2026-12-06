# ORM & Migration Tooling Reference

Apply this reference alongside the active engine reference when migrations are generated, tested, or executed through an **ORM or migration framework**.

---

## 1. Universal Rules, Test-Runner Traps & 3 AM Pre-Unlock Protocol

- **Always inspect generated SQL**: ORM schema-diff generators routinely turn column renames into **`DROP COLUMN` + `ADD COLUMN`**.
- **Check `git log` before editing**: Never edit already-applied/released migration files; only edit unreleased local draft migrations.
- **Inspect test-runner DB config before running tests**: `php artisan test` (`RefreshDatabase`), `rspec`, `pytest`, and Jest/Vitest hooks often run `migrate:fresh`, `db:schema:load`, or `TRUNCATE` against `.env`'s active DB if no isolated test DB is configured.
- **Direct URLs**: Use non-pooled connections (`directUrl`)—never PgBouncer/Supavisor transaction pooling.
- **Mandatory 3 AM Pre-Unlock Protocol (Human Approval Required under `R-DB-03` — Never Autonomous!)**:
  1. Freeze CI/CD / GitOps auto-retries.
  2. Confirm **0 active runner pods/PIDs** and inspect `pg_blocking_pids()` / `SHOW PROCESSLIST` before any kill/unlock.
  3. Verify the **physical schema state** on disk so you know whether the failed migration partially applied.
  4. Only with explicit human approval, execute the runner unlock command below.

---

## 2. Framework-Specific Rules, Banned Commands & Unlocks

### Prisma
- **Banned on `Protected` DBs (and require confirmation on `Local Dev`)**: `prisma migrate reset`, `prisma db push --force-reset`, `prisma db push --accept-data-loss`.
- **Handling `migrate dev` safely**: `prisma migrate dev` touches `DATABASE_URL` + shadow DB and prompts/resets on drift. Run it only on `Disposable` or confirmed `Local Dev` targets; for offline SQL generation without touching any DB, use `prisma migrate diff --from-migrations ./prisma/migrations --to-schema-datamodel ./prisma/schema.prisma --script` (or `--create-only` against a local disposable DB).
- **Solving `CONCURRENTLY` + timeout deadlock**: Prisma uses the PostgreSQL simple query protocol—a `migration.sql` with **1 single statement** (no `SET` statement inside the file!) runs outside a transaction (`CREATE INDEX CONCURRENTLY` succeeds), whereas **>1 statement** wraps in a transaction and fails. Set `statement_timeout=0` via `directUrl` URI options (`?options=-c%20statement_timeout%3D0`) or `ALTER ROLE <migrator> SET statement_timeout = 0;` instead of adding `SET` to `migration.sql`.
- **Deploy & 3 AM unlock**: Deploy via `prisma migrate deploy` (forward-only). Unlock `_prisma_migrations` via `prisma migrate resolve --rolled-back <name>` or `--applied <name>`.

### Laravel (Eloquent / Artisan)
- **Banned on `Protected` DBs**: `php artisan migrate:fresh`, `migrate:refresh`, `migrate:reset`, `db:wipe` (allowed on `Disposable` test DBs; verify `phpunit.xml` / `.env.testing` before `RefreshDatabase`).
- **Safe workflow**: Preview SQL with `php artisan migrate --pretend`. Inspect `->change()` diffs. Avoid live Eloquent models/observers inside migrations—use `DB::table(...)` or separate chunked Artisan commands.

### Django
- **Banned on `Protected` DBs**: `python manage.py flush`, `reset_db`.
- **Safe workflow & 3 AM**: Use `apps.get_model("app", "Model")` in `RunPython`, `SeparateDatabaseAndState` for Expand/Contract, `atomic = False` for `AddIndexConcurrently`, and `sqlmigrate`. 3 AM metadata fix (after verifying physical DB): `python manage.py migrate --fake <app> <migration>`.

### Rails (ActiveRecord)
- **Banned on `Protected` DBs**: `rails db:drop`, `rails db:schema:load`, `rails db:reset`.
- **Safe workflow & 3 AM**: Use `disable_ddl_transaction!` for `algorithm: :concurrently`, `self.ignored_columns` before column drops, `strong_migrations`, and direct non-pooler URL. 3 AM unlock: inspect `schema_migrations` table + PG advisory locks.

### Alembic (SQLAlchemy)
- **Banned on `Protected` DBs**: `alembic downgrade base`.
- **Safe workflow & 3 AM**: `autogenerate` misses partial indexes, `CHECK`, `server_default` nuances, enums, and turns renames into drop+add. Use `autocommit_block()` for PG `CONCURRENTLY` and `batch_alter_table()` for SQLite 12-step rebuilds. 3 AM metadata fix: `alembic stamp <rev>`.

### EF Core (.NET)
- **Banned on `Protected` DBs**: `Database.EnsureDeleted()`, `dotnet ef database drop`. Never auto-run `Database.Migrate()` on horizontally scaled startup.
- **PostgreSQL `--idempotent` caveat**: `dotnet ef migrations script --idempotent` wraps DDL in `DO $EF$ ... END $EF$;` blocks which **break `CREATE INDEX CONCURRENTLY`**—split concurrent indexes outside the idempotent block. 3 AM fix: reconcile `__EFMigrationsHistory`.

### TypeORM / Sequelize / Drizzle / Knex / GORM / Ent
- **Banned on `Protected` DBs**: `synchronize: true`, `sequelize.sync({ force/alter: true })`, `knex migrate:rollback --all`, `drizzle-kit push` (prefer `drizzle-kit generate` + reviewed SQL; forward-only by default), `GORM AutoMigrate` / `ent.Schema.Create` on production. Knex PG `CONCURRENTLY`: `exports.config = { transaction: false };`.

### Flyway / Liquibase / Goose / golang-migrate / Atlas
- **Banned on `Protected` DBs**: `flyway clean`, `liquibase drop-all`, `goose reset`.
- **3 AM unlocks (after Pre-Unlock Protocol!)**: `flyway repair`, `liquibase release-locks` (`DATABASECHANGELOGLOCK`), `migrate force <version>` (`schema_migrations.dirty`). Use `-- +goose NO TRANSACTION` in Goose and `atlas migrate lint` in CI.
